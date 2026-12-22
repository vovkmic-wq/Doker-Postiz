package main

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"unsafe"
)

var switchInvalid = errors.New("NEWS_SWITCH_JOURNAL_INVALID")

const pendingSwitch = "pending-switch"
const switchFlags = syscall.O_CLOEXEC | syscall.O_NOFOLLOW | syscall.O_NONBLOCK

// The caller holds both locks. Anchor every operation to an open directory;
// no component in a supplied absolute path may be a symlink.
func switchDir(path string, private bool) (*os.File, error) {
	if !filepath.IsAbs(path) || filepath.Clean(path) != path || path == "/" {
		return nil, switchInvalid
	}
	fd, e := syscall.Open("/", switchFlags|syscall.O_DIRECTORY, 0)
	if e != nil {
		return nil, e
	}
	for _, part := range strings.Split(path[1:], "/") {
		n, err := syscall.Openat(fd, part, switchFlags|syscall.O_DIRECTORY, 0)
		syscall.Close(fd)
		if err != nil {
			return nil, err
		}
		fd = n
	}
	var st syscall.Stat_t
	if private && (syscall.Fstat(fd, &st) != nil || st.Uid != 0 || st.Gid != 0 || st.Mode&07777 != 0700) {
		syscall.Close(fd)
		return nil, switchInvalid
	}
	return os.NewFile(uintptr(fd), path), nil
}
func journalRead(d *os.File, name string, private bool) ([]byte, error) {
	fd, e := syscall.Openat(int(d.Fd()), name, switchFlags|syscall.O_RDONLY, 0)
	if e != nil {
		return nil, e
	}
	f := os.NewFile(uintptr(fd), name)
	defer f.Close()
	gid, mode := uint32(10001), uint32(0640)
	if private {
		gid, mode = 0, 0600
	}
	var st, end syscall.Stat_t
	if syscall.Fstat(fd, &st) != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Mode&07777 != mode || st.Uid != 0 || st.Gid != gid || st.Nlink != 1 || st.Size < 1 || st.Size > 16<<20 {
		return nil, switchInvalid
	}
	b, e := io.ReadAll(io.LimitReader(f, st.Size+1))
	if e != nil || int64(len(b)) != st.Size || syscall.Fstat(fd, &end) != nil || st.Ctim != end.Ctim || st.Mtim != end.Mtim {
		return nil, switchInvalid
	}
	return b, nil
}
func switchCurrent(path string) ([]byte, error) {
	dir, e := switchDir(filepath.Dir(path), false)
	if e != nil {
		return nil, e
	}
	defer dir.Close()
	return journalRead(dir, filepath.Base(path), false)
}
func switchToken() string {
	var b [16]byte
	rand.Read(b[:])
	return hex.EncodeToString(b[:])
}
func switchWrite(d *os.File, name string, data []byte, private bool) error {
	fd, e := syscall.Openat(int(d.Fd()), name, switchFlags|syscall.O_WRONLY|syscall.O_CREAT|syscall.O_EXCL, 0600)
	if e != nil {
		return e
	}
	f := os.NewFile(uintptr(fd), name)
	defer f.Close()
	gid, mode := 0, os.FileMode(0600)
	if !private {
		gid, mode = 10001, 0640
	}
	if e = f.Chown(0, gid); e != nil {
		return e
	}
	if e = f.Chmod(mode); e != nil {
		return e
	}
	if _, e = f.Write(data); e != nil {
		return e
	}
	if e = f.Sync(); e != nil {
		return e
	}
	return f.Close()
}
func switchReplace(path string, want, data []byte) error {
	d, e := switchDir(filepath.Dir(path), false)
	if e != nil {
		return e
	}
	defer d.Close()
	name, tmp := filepath.Base(path), ".switch-"+switchToken()
	if e = switchWrite(d, tmp, data, false); e != nil {
		return e
	}
	for n, b := range map[string][]byte{name: want, tmp: data} {
		v, e := journalRead(d, n, false)
		if e != nil || !bytes.Equal(v, b) {
			return switchInvalid
		}
	}
	if e = syscall.Renameat(int(d.Fd()), tmp, int(d.Fd()), name); e != nil {
		return e
	}
	if e = d.Sync(); e != nil {
		return e
	}
	v, e := switchCurrent(path)
	if e != nil || !bytes.Equal(v, data) {
		return switchInvalid
	}
	return nil
}
func switchRename(dir *os.File, src, dst string) error {
	a, e := syscall.BytePtrFromString(src)
	if e != nil {
		return e
	}
	b, e := syscall.BytePtrFromString(dst)
	if e != nil {
		return e
	}
	// Linux amd64 renameat2(RENAME_NOREPLACE).
	_, _, errno := syscall.Syscall6(316, dir.Fd(), uintptr(unsafe.Pointer(a)), dir.Fd(), uintptr(unsafe.Pointer(b)), 1, 0)
	if errno != 0 {
		return errno
	}
	return dir.Sync()
}
func switchPaths(paths []string) bool {
	seen := map[string]bool{}
	for _, p := range paths {
		if !filepath.IsAbs(p) || filepath.Clean(p) != p || seen[p] {
			return false
		}
		seen[p] = true
	}
	return len(paths) > 0
}
func switchAbsent(path string) bool { _, e := os.Lstat(path); return errors.Is(e, os.ErrNotExist) }
func journalCheck(paths []string, expected [][]byte) error {
	for i, path := range paths {
		raw, e := switchCurrent(path)
		if e != nil || !bytes.Equal(raw, expected[i]) {
			return switchInvalid
		}
	}
	return nil
}

func installSwitch(folder string, paths []string, old, next [][]byte) error {
	return switchInstall(folder, paths, old, next, nil)
}
func switchInstall(folder string, paths []string, old, next [][]byte, checkpoint func(int) error) error {
	if !switchPaths(paths) || len(paths) != len(old) || len(paths) != len(next) {
		return switchInvalid
	}
	d, e := switchDir(folder, true)
	if e != nil {
		return e
	}
	defer d.Close()
	done := "before-" + sum(next[len(next)-1])
	if !switchAbsent(filepath.Join(folder, pendingSwitch)) || !switchAbsent(filepath.Join(folder, done)) || journalCheck(paths, old) != nil {
		return switchInvalid
	}
	manifest := [][]string{{}, {}}
	for i := range paths {
		if len(next[i]) == 0 || len(next[i]) > 16<<20 {
			return switchInvalid
		}
		manifest[0] = append(manifest[0], sum(old[i]))
		manifest[1] = append(manifest[1], sum(next[i]))
	}
	tmp := ".pending-" + switchToken()
	if e = syscall.Mkdirat(int(d.Fd()), tmp, 0700); e != nil {
		return e
	}
	journal, e := switchDir(filepath.Join(folder, tmp), true)
	if e != nil {
		return e
	}
	defer journal.Close()
	for i, data := range old {
		if e = switchWrite(journal, strconv.Itoa(i), data, true); e != nil {
			return e
		}
	}
	raw, e := json.Marshal(manifest)
	if e != nil {
		return e
	}
	if e = switchWrite(journal, "manifest", raw, true); e != nil {
		return e
	}
	if e = journal.Sync(); e != nil {
		return e
	}
	if e = journalCheck(paths, old); e != nil {
		return e
	}
	if e = switchRename(d, tmp, pendingSwitch); e != nil {
		return e
	}
	if checkpoint != nil {
		if e = checkpoint(0); e != nil {
			return e
		}
	}
	for i, path := range paths {
		if e = switchReplace(path, old[i], next[i]); e != nil {
			return e
		}
		if checkpoint != nil {
			if e = checkpoint(i + 1); e != nil {
				return e
			}
		}
	}
	if e = journalCheck(paths, next); e != nil {
		return e
	}
	return switchRename(d, pendingSwitch, done)
}

func recoverSwitch(folder string, paths []string) (bool, error) {
	if !switchPaths(paths) {
		return false, switchInvalid
	}
	d, e := switchDir(folder, true)
	if e != nil {
		return false, e
	}
	defer d.Close()
	path := filepath.Join(folder, pendingSwitch)
	if switchAbsent(path) {
		return false, nil
	}
	journal, e := switchDir(path, true)
	if e != nil {
		return false, e
	}
	defer journal.Close()
	names, e := journal.Readdirnames(len(paths) + 2)
	if e != nil || len(names) != len(paths)+1 {
		return false, switchInvalid
	}
	raw, e := journalRead(journal, "manifest", true)
	var hashes [][]string
	if e != nil || json.Unmarshal(raw, &hashes) != nil || len(hashes) != 2 || len(hashes[0]) != len(paths) || len(hashes[1]) != len(paths) {
		return false, switchInvalid
	}
	old, cur := make([][]byte, len(paths)), make([][]byte, len(paths))
	// Validate the entire journal and live set before restoring any file.
	for i, p := range paths {
		b, e := journalRead(journal, strconv.Itoa(i), true)
		if e != nil || sum(b) != hashes[0][i] || len(hashes[1][i]) != 64 || strings.ToLower(hashes[1][i]) != hashes[1][i] {
			return false, switchInvalid
		}
		if _, e = hex.DecodeString(hashes[1][i]); e != nil {
			return false, switchInvalid
		}
		current, e := switchCurrent(p)
		if e != nil || (!bytes.Equal(current, b) && sum(current) != hashes[1][i]) {
			return false, switchInvalid
		}
		old[i], cur[i] = b, current
	}
	for i := len(paths) - 1; i >= 0; i-- {
		if !bytes.Equal(cur[i], old[i]) {
			if e = switchReplace(paths[i], cur[i], old[i]); e != nil {
				return false, e
			}
		}
	}
	if e = journalCheck(paths, old); e != nil {
		return false, e
	}
	if e = switchRename(d, pendingSwitch, "interrupted-"+switchToken()); e != nil {
		return false, e
	}
	return true, nil
}
