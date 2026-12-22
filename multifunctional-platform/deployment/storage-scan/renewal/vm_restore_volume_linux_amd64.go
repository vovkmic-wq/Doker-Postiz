package renewal

import (
	"archive/tar"
	"bufio"
	"bytes"
	"compress/gzip"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"io/fs"
	"os"
	"path"
	"path/filepath"
	"strings"
	"syscall"
	"unicode/utf8"
)

var badVolume = errors.New("STORAGE_RESTORE_VOLUME_INVENTORY_MISMATCH")

type volumeReader struct {
	ctx context.Context
	r   io.Reader
}

func (v volumeReader) Read(b []byte) (int, error) {
	if e := v.ctx.Err(); e != nil {
		return 0, e
	}
	return v.r.Read(b)
}

type volumeMember struct {
	name     string
	uid, gid int
	mode     os.FileMode
}

// Extract only the explicit, parent-first tree emitted by volume_checkpoint.
// Use a private, newly created workspace and never install special mode bits.
func unpackVolume(ctx context.Context, src io.Reader, target string, count int, limit int64) error {
	if count < 1 || limit < 0 {
		return badVolume
	}
	if e := os.Mkdir(target, 0700); e != nil {
		return badVolume
	}
	root, e := os.OpenRoot(target)
	if e != nil {
		return badVolume
	}
	defer root.Close()
	b := bufio.NewReader(volumeReader{ctx, src})
	var r io.Reader = b
	if magic, _ := b.Peek(2); bytes.Equal(magic, []byte{31, 139}) {
		gz, e := gzip.NewReader(b)
		if e != nil {
			return badVolume
		}
		defer gz.Close()
		r = gz
	}
	tr := tar.NewReader(r)
	dirs := map[string]bool{}
	var rows []volumeMember
	for {
		h, e := tr.Next()
		if e == io.EOF {
			break
		}
		if e != nil || len(rows) >= count || h.Uid < 0 || h.Gid < 0 || h.Uid >= 4294967295 || h.Gid >= 4294967295 || h.Mode < 0 || h.Mode > 0777 || h.Size < 0 || h.Size > limit {
			return badVolume
		}
		isdir := h.Typeflag == tar.TypeDir
		name := h.Name
		if isdir {
			name = strings.TrimSuffix(name, "/")
		}
		if !fs.ValidPath(name) || !utf8.ValidString(name) || h.Linkname != "" || (!isdir && h.Typeflag != tar.TypeReg) || isdir && h.Size != 0 {
			return badVolume
		}
		if _, ok := dirs[name]; ok {
			return badVolume
		}
		if len(rows) == 0 {
			if name != "." || !isdir {
				return badVolume
			}
		} else if !dirs[path.Dir(name)] {
			return badVolume
		}
		dirs[name] = isdir
		if isdir {
			if name != "." && root.Mkdir(name, 0700) != nil {
				return badVolume
			}
		} else {
			f, e := root.OpenFile(name, os.O_CREATE|os.O_WRONLY|os.O_EXCL, 0600)
			if e != nil {
				return badVolume
			}
			n, e := io.CopyN(f, volumeReader{ctx, tr}, h.Size)
			if f.Close() != nil || e != nil || n != h.Size {
				return badVolume
			}
			limit -= n
		}
		rows = append(rows, volumeMember{name, h.Uid, h.Gid, os.FileMode(h.Mode)})
	}
	// Read through the gzip trailer, accepting only tar padding.
	tail, e := io.ReadAll(io.LimitReader(r, 10241))
	if e != nil || len(tail) > 10240 || len(bytes.Trim(tail, "\x00")) != 0 || len(rows) != count {
		return badVolume
	}
	for i := len(rows) - 1; i >= 0; i-- {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		v := rows[i]
		f, e := root.Open(v.name)
		if e != nil {
			return badVolume
		}
		e = f.Chown(v.uid, v.gid)
		if e == nil {
			e = f.Chmod(v.mode)
		}
		if f.Close() != nil || e != nil {
			return badVolume
		}
	}
	return nil
}

// Match os.walk: record immediate directories, then files, then descend.
func volumeInventory(ctx context.Context, target string) (string, int, error) {
	root, e := os.OpenRoot(target)
	if e != nil {
		return "", 0, badVolume
	}
	defer root.Close()
	sum := sha256.New()
	sum.Write([]byte("["))
	count := 0
	record := func(name string, dir bool) error {
		if ctx.Err() != nil || !fs.ValidPath(name) {
			return badVolume
		}
		info, e := root.Lstat(name)
		if e != nil || dir != info.IsDir() || !dir && !info.Mode().IsRegular() {
			return badVolume
		}
		st := info.Sys().(*syscall.Stat_t)
		row := document{"path": name, "kind": "dir", "size": 0, "mode": st.Mode & 07777, "uid": st.Uid, "gid": st.Gid, "sha256": nil}
		if !dir {
			f, e := root.Open(name)
			if e != nil {
				return badVolume
			}
			h := sha256.New()
			n, e := io.Copy(h, volumeReader{ctx, f})
			after, statErr := f.Stat()
			if f.Close() != nil || e != nil || statErr != nil || !os.SameFile(info, after) || n != info.Size() || after.Sys().(*syscall.Stat_t).Ctim != st.Ctim {
				return badVolume
			}
			row["kind"] = "file"
			row["size"] = n
			row["sha256"] = hex.EncodeToString(h.Sum(nil))
		}
		if count > 0 {
			sum.Write([]byte(","))
		}
		sum.Write(volumeJSON(row))
		count++
		return nil
	}
	if record(".", true) != nil {
		return "", 0, badVolume
	}
	var walk func(string) error
	walk = func(parent string) error {
		entries, e := fs.ReadDir(root.FS(), parent)
		if e != nil {
			return badVolume
		}
		var sub []string
		for _, dir := range []bool{true, false} {
			for _, entry := range entries {
				if entry.IsDir() != dir {
					continue
				}
				name := path.Join(parent, entry.Name())
				if record(name, dir) != nil {
					return badVolume
				}
				if dir {
					sub = append(sub, name)
				}
			}
		}
		for _, child := range sub {
			if walk(child) != nil {
				return badVolume
			}
		}
		return nil
	}
	if walk(".") != nil {
		return "", 0, badVolume
	}
	sum.Write([]byte("]"))
	return hex.EncodeToString(sum.Sum(nil)), count, nil
}

// Python ensure_ascii=False preserves Unicode separators. Skip escaped
// backslashes so a literal six-character filename stays distinct.
func volumeJSON(row document) []byte {
	b := canonical(row)
	if !bytes.Contains(b, []byte(`\u202`)) {
		return b
	}
	var result bytes.Buffer
	for i := 0; i < len(b); i++ {
		if b[i] == '\\' && i+1 < len(b) {
			if i+6 <= len(b) && b[i+1] == 'u' && (string(b[i:i+6]) == `\u2028` || string(b[i:i+6]) == `\u2029`) {
				result.WriteRune(rune(0x2028 + int(b[i+5]-'8')))
				i += 5
				continue
			}
			result.WriteByte(b[i])
			i++
		}
		result.WriteByte(b[i])
	}
	return result.Bytes()
}

func restoreVolume(ctx context.Context, archive, scratch, expected string, count int, limit int64, check func(string) error) (err error) {
	if !shaPattern.MatchString(expected) {
		return badVolume
	}
	work, e := os.MkdirTemp(scratch, "news-restore-")
	if e != nil {
		return badVolume
	}
	defer func() {
		if os.RemoveAll(work) != nil {
			err = errors.Join(err, cleanupUnknown)
		}
	}()
	target := filepath.Join(work, "volume")
	src, e := os.Open(archive)
	if e != nil {
		return badVolume
	}
	e = unpackVolume(ctx, src, target, count, limit)
	if src.Close() != nil || e != nil {
		return badVolume
	}
	observed, n, e := volumeInventory(ctx, target)
	if e != nil || n != count || observed != expected {
		return badVolume
	}
	if check != nil {
		return check(target)
	}
	return nil
}
