package main

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"math"
	"os"
	"strings"
	"syscall"
)

var errObserverFiles = errors.New("NEWS_OBSERVER_FILES_INVALID")

func observerMountID(f *os.File) string {
	data, e := os.ReadFile(fmt.Sprintf("/proc/self/fdinfo/%d", f.Fd()))
	if e == nil {
		for _, line := range strings.Split(string(data), "\n") {
			if strings.HasPrefix(line, "mnt_id:") {
				return strings.TrimSpace(line[7:])
			}
		}
	}
	return ""
}
func observerNameOK(s string) bool {
	return s != "" && s != "." && s != ".." && !strings.ContainsAny(s, "/\\\x00")
}

func observerOpen(d *os.File, name, mid string, flags int) (*os.File, error) {
	if !observerNameOK(name) || mid == "" {
		return nil, errObserverFiles
	}
	fd, e := syscall.Openat(int(d.Fd()), name, flags|syscall.O_NOFOLLOW|syscall.O_NONBLOCK|syscall.O_CLOEXEC, 0600)
	if e != nil {
		return nil, e
	}
	f := os.NewFile(uintptr(fd), name)
	if observerMountID(f) != mid {
		f.Close()
		return nil, errObserverFiles
	}
	return f, nil
}

// Stream exactly the pinned bytes. An input may be larger than RAM.
func observerStream(dir *os.File, mid string, row observerRow, checking bool, out io.Writer) error {
	f, e := observerOpen(dir, row.Artifact, mid, syscall.O_RDONLY)
	if e != nil {
		return e
	}
	defer f.Close()
	var a, z syscall.Stat_t
	if syscall.Fstat(int(f.Fd()), &a) != nil || a.Mode&syscall.S_IFMT != syscall.S_IFREG || a.Nlink != 1 || a.Size != row.Size {
		return errObserverFiles
	}
	if checking && (a.Mode&07777 != 0440 || a.Uid != 0 || a.Gid != 10001) {
		return errObserverFiles
	}
	h := sha256.New()
	if _, e = io.CopyN(io.MultiWriter(out, h), f, row.Size); e != nil {
		return e
	}
	if hex.EncodeToString(h.Sum(nil)) != row.Hash || syscall.Fstat(int(f.Fd()), &z) != nil || a.Ctim != z.Ctim || a.Mtim != z.Mtim || z.Size != row.Size || z.Nlink != 1 {
		return errObserverFiles
	}
	return nil
}
func observerDirCheck(root, dir *os.File, name, mid string, rows []observerRow) error {
	var st, end syscall.Stat_t
	if syscall.Fstat(int(dir.Fd()), &st) != nil || st.Mode&07777 != 0750 || st.Uid != 0 || st.Gid != 10001 {
		return errObserverFiles
	}
	names, e := dir.Readdirnames(len(rows) + 1)
	if e != nil || len(names) != len(rows) {
		return errObserverFiles
	}
	for _, r := range rows {
		if e = observerStream(dir, mid, r, true, io.Discard); e != nil {
			return e
		}
	}
	current, e := observerOpen(root, name, mid, syscall.O_DIRECTORY)
	if e != nil {
		return e
	}
	defer current.Close()
	if syscall.Fstat(int(current.Fd()), &end) != nil || st.Ino != end.Ino || st.Dev != end.Dev || st.Ctim != end.Ctim || st.Mtim != end.Mtim {
		return errObserverFiles
	}
	return nil
}

func observerFiles(root *os.File, cp string, rows []observerRow, verifyOnly bool, room func(int64, int64) error, recheck func() error) error {
	if root == nil || !observerNameOK(cp) || len(rows) == 0 {
		return errObserverFiles
	}
	var total int64
	seen := map[string]bool{}
	for _, r := range rows {
		if !observerNameOK(r.Artifact) || seen[r.Artifact] || r.Size <= 0 || r.Size > math.MaxInt64-total-4096 {
			return errObserverFiles
		}
		seen[r.Artifact] = true
		total += r.Size + 4096
	}
	mid := observerMountID(root)
	name := "observer-" + cp
	existing, e := observerOpen(root, name, mid, syscall.O_DIRECTORY)
	if e == nil {
		defer existing.Close()
		if e = observerDirCheck(root, existing, name, mid, rows); e != nil {
			return e
		}
		if verifyOnly {
			return nil
		}
		return root.Sync()
	}
	if e != syscall.ENOENT || verifyOnly {
		return e
	}
	if room == nil || recheck == nil {
		return errObserverFiles
	}
	source, e := observerOpen(root, cp, mid, syscall.O_DIRECTORY)
	if e != nil {
		return e
	}
	defer source.Close()
	if e = room(total, 32); e != nil {
		return e
	}
	tmp := ".observer-" + switchToken()
	if e = syscall.Mkdirat(int(root.Fd()), tmp, 0700); e != nil {
		return e
	}
	dest, e := observerOpen(root, tmp, mid, syscall.O_DIRECTORY)
	if e != nil {
		return e
	}
	defer dest.Close()
	// Keep handles to our own created files. On failure reclaim only those
	// still named by their original inode under the unpublished directory.
	created := map[string]*os.File{}
	sealed := map[string]syscall.Stat_t{}
	published := false
	defer func() {
		if !published {
			// A displaced staging directory no longer belongs to this path.
			cur, err := observerOpen(root, tmp, mid, syscall.O_DIRECTORY)
			if err != nil {
				published = true
			} else {
				a, ea := cur.Stat()
				b, eb := dest.Stat()
				cur.Close()
				if ea != nil || eb != nil || !os.SameFile(a, b) {
					published = true
				}
			}
		}
		for n, f := range created {
			if !published {
				cur, err := observerOpen(dest, n, mid, syscall.O_RDONLY)
				if err == nil {
					a, ea := cur.Stat()
					b, eb := f.Stat()
					if ea == nil && eb == nil && os.SameFile(a, b) {
						_ = syscall.Unlinkat(int(dest.Fd()), n)
					}
					cur.Close()
				}
			}
			f.Close()
		}
		if !published {
			// rmdir never removes a nonempty directory.
			_ = syscall.Rmdir(fmt.Sprintf("/proc/self/fd/%d/%s", root.Fd(), tmp))
		}
	}()
	for _, r := range rows {
		if e = room(r.Size+4096, 2); e != nil {
			return e
		}
		f, e := observerOpen(dest, r.Artifact, mid, syscall.O_WRONLY|syscall.O_CREAT|syscall.O_EXCL)
		if e != nil {
			return e
		}
		created[r.Artifact] = f
		if e = observerStream(source, mid, r, false, f); e != nil {
			return e
		}
		if e = f.Chown(0, 10001); e != nil {
			return e
		}
		if e = f.Chmod(0440); e != nil {
			return e
		}
		if e = f.Sync(); e != nil {
			return e
		}
		var st syscall.Stat_t
		if e = syscall.Fstat(int(f.Fd()), &st); e != nil {
			return e
		}
		sealed[r.Artifact] = st
	}
	if e = dest.Chown(0, 10001); e != nil {
		return e
	}
	if e = dest.Chmod(0750); e != nil {
		return e
	}
	if e = dest.Sync(); e != nil {
		return e
	}
	var before, after syscall.Stat_t
	if e = syscall.Fstat(int(dest.Fd()), &before); e != nil {
		return e
	}
	if e = observerDirCheck(root, dest, tmp, mid, rows); e != nil {
		return e
	}
	if e = room(0, 0); e != nil {
		return e
	}
	if e = recheck(); e != nil {
		return e
	}
	current, e := observerOpen(root, tmp, mid, syscall.O_DIRECTORY)
	if e != nil {
		return e
	}
	defer current.Close()
	a, ea := current.Stat()
	b, eb := dest.Stat()
	if ea != nil || eb != nil || !os.SameFile(a, b) {
		return errObserverFiles
	}
	if syscall.Fstat(int(current.Fd()), &after) != nil || before.Ctim != after.Ctim || before.Mtim != after.Mtim {
		return errObserverFiles
	}
	for n, f := range created {
		var st syscall.Stat_t
		if syscall.Fstat(int(f.Fd()), &st) != nil || st.Ctim != sealed[n].Ctim || st.Mtim != sealed[n].Mtim || st.Nlink != 1 {
			return errObserverFiles
		}
	}
	// rename can succeed even if the following parent fsync fails. Never
	// remove files once the publish attempt begins.
	published = true
	if e = switchRename(root, tmp, name); e != nil {
		if e == syscall.EEXIST {
			published = false
		}
		return e
	}
	installed, e := observerOpen(root, name, mid, syscall.O_DIRECTORY)
	if e != nil {
		return e
	}
	defer installed.Close()
	info, e := installed.Stat()
	if e != nil || !os.SameFile(info, b) {
		return errObserverFiles
	}
	return nil
}
