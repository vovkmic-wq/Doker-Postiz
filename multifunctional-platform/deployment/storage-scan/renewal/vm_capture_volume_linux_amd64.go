package renewal

import (
	"archive/tar"
	"compress/gzip"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"slices"
	"sort"
	"strconv"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

var captureVolumeInvalid = errors.New("STORAGE_CAPTURE_VOLUME_INVALID")
var captureVolumeChanged = errors.New("STORAGE_CAPTURE_VOLUME_CHANGED")

type captureVolumeEntry struct {
	path           string
	dev, ino       uint64
	uid, gid, mode uint32
	size           int64
	mtime, ctime   syscall.Timespec
}

// Open an O_PATH descriptor before trusting the entry type. Neither a FIFO
// nor a device can be read by substituting it for an inventoried file.
func inspectVolumeEntry(root int, name string) (captureVolumeEntry, *os.File, error) {
	var zero captureVolumeEntry
	if !fs.ValidPath(name) {
		return zero, nil, captureVolumeInvalid
	}
	p, e := syscall.BytePtrFromString(name)
	if e != nil {
		return zero, nil, e
	}
	// Linux amd64 openat2: NO_XDEV, NO_SYMLINKS, BENEATH.
	how := [3]uint64{0x200000 | syscall.O_CLOEXEC, 0, 1 | 4 | 8}
	fd, _, errno := syscall.Syscall6(437, uintptr(root), uintptr(unsafe.Pointer(p)), uintptr(unsafe.Pointer(&how)), unsafe.Sizeof(how), 0, 0)
	if errno != 0 {
		return zero, nil, errno
	}
	defer syscall.Close(int(fd))
	var s syscall.Stat_t
	if syscall.Fstat(int(fd), &s) != nil || s.Mode&07000 != 0 || s.Uid == ^uint32(0) || s.Gid == ^uint32(0) {
		return zero, nil, captureVolumeInvalid
	}
	kind := s.Mode & syscall.S_IFMT
	if kind != syscall.S_IFDIR && (kind != syscall.S_IFREG || s.Nlink != 1) {
		return zero, nil, captureVolumeInvalid
	}
	f, e := os.Open("/proc/self/fd/" + strconv.Itoa(int(fd)))
	if e != nil {
		return zero, nil, e
	}
	return captureVolumeEntry{name, s.Dev, s.Ino, s.Uid, s.Gid, s.Mode, s.Size, s.Mtim, s.Ctim}, f, nil
}

func (v captureVolumeEntry) dir() bool { return v.mode&syscall.S_IFMT == syscall.S_IFDIR }

// List immediate directories and files separately before descending, as in
// volume_checkpoint.inventory. This pass also pins metadata before reading.
func captureVolumeList(ctx context.Context, root int) ([]captureVolumeEntry, error) {
	var rows []captureVolumeEntry
	var walk func(string) error
	walk = func(parent string) error {
		if err := ctx.Err(); err != nil {
			return err
		}
		d, f, e := inspectVolumeEntry(root, parent)
		if e != nil {
			return e
		}
		names, e := f.Readdirnames(-1)
		if f.Close() != nil || e != nil || !d.dir() {
			return captureVolumeInvalid
		}
		if parent == "." {
			rows = append(rows, d)
		}
		sort.Strings(names)
		var dirs, files []captureVolumeEntry
		for _, part := range names {
			if err := ctx.Err(); err != nil {
				return err
			}
			v, h, e := inspectVolumeEntry(root, filepath.Join(parent, part))
			if e != nil {
				return e
			}
			if e = h.Close(); e != nil {
				return e
			}
			if v.dir() {
				dirs = append(dirs, v)
			} else {
				files = append(files, v)
			}
		}
		rows = append(rows, dirs...)
		rows = append(rows, files...)
		for _, child := range dirs {
			if e = walk(child.path); e != nil {
				return e
			}
		}
		return nil
	}
	if e := walk("."); e != nil {
		return nil, e
	}
	return rows, nil
}

func writeVolumeTree(ctx context.Context, root int, rows []captureVolumeEntry, out io.Writer) (string, error) {
	inventory := sha256.New()
	inventory.Write([]byte("["))
	tw := tar.NewWriter(out)
	for i, v := range rows {
		if e := ctx.Err(); e != nil {
			return "", e
		}
		current, f, e := inspectVolumeEntry(root, v.path)
		if e != nil {
			return "", e
		}
		if current != v {
			f.Close()
			return "", captureVolumeChanged
		}
		header := tar.Header{Format: tar.FormatPAX, Name: v.path, Mode: int64(v.mode & 0777), Uid: int(v.uid), Gid: int(v.gid), Typeflag: tar.TypeReg, Size: v.size, ModTime: time.Unix(v.mtime.Sec, v.mtime.Nsec)}
		kind := "file"
		if v.dir() {
			header.Size = 0
			header.Typeflag = tar.TypeDir
			kind = "dir"
		}
		if e = tw.WriteHeader(&header); e != nil {
			f.Close()
			return "", e
		}
		var hash any
		if !v.dir() {
			h := sha256.New()
			if _, e = io.CopyN(io.MultiWriter(tw, h), volumeReader{ctx, f}, v.size); e != nil {
				f.Close()
				return "", e
			}
			hash = hex.EncodeToString(h.Sum(nil))
		}
		if e = f.Close(); e != nil {
			return "", e
		}
		if i > 0 {
			inventory.Write([]byte(","))
		}
		inventory.Write(volumeJSON(document{"path": v.path, "kind": kind, "size": header.Size, "mode": header.Mode, "uid": v.uid, "gid": v.gid, "sha256": hash}))
	}
	if e := tw.Close(); e != nil {
		return "", e
	}
	inventory.Write([]byte("]"))
	return hex.EncodeToString(inventory.Sum(nil)), nil
}

func captureVolume(ctx context.Context, source, output string, compress bool) (document, error) {
	parent := filepath.Dir(output)
	for _, p := range []string{source, parent} {
		real, e := filepath.EvalSymlinks(p)
		if !filepath.IsAbs(p) || e != nil || real != p {
			return nil, captureVolumeInvalid
		}
	}
	if source == "/" || filepath.Clean(output) != output || output == source || strings.HasPrefix(output, source+"/") {
		return nil, captureVolumeInvalid
	}
	root, e := syscall.Open(source, syscall.O_RDONLY|syscall.O_DIRECTORY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if e != nil {
		return nil, e
	}
	defer syscall.Close(root)
	dest, e := syscall.Open(parent, syscall.O_RDONLY|syscall.O_DIRECTORY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if e != nil {
		return nil, e
	}
	defer syscall.Close(dest)
	rows, e := captureVolumeList(ctx, root)
	if e != nil {
		return nil, e
	}
	temp, e := stageInput(dest, nil)
	if e != nil {
		return nil, e
	}
	defer temp.Close()
	h := sha256.New()
	writer := io.MultiWriter(temp, h)
	var gz *gzip.Writer
	if compress {
		gz, e = gzip.NewWriterLevel(writer, gzip.BestSpeed)
		if e != nil {
			return nil, e
		}
		writer = gz
	}
	inv, e := writeVolumeTree(ctx, root, rows, writer)
	if e != nil {
		return nil, e
	}
	if gz != nil {
		if e = gz.Close(); e != nil {
			return nil, e
		}
	}
	if e = temp.Sync(); e != nil {
		return nil, e
	}
	st, e := temp.Stat()
	if e != nil {
		return nil, e
	}
	if e = verifyVolumeTree(ctx, root, source, rows, inv); e != nil {
		return nil, e
	}
	from, e := syscall.BytePtrFromString("/proc/self/fd/" + strconv.Itoa(int(temp.Fd())))
	if e != nil {
		return nil, e
	}
	to, e := syscall.BytePtrFromString(filepath.Base(output))
	if e != nil {
		return nil, e
	}
	if e = ctx.Err(); e != nil {
		return nil, e
	}
	_, _, errno := syscall.Syscall6(syscall.SYS_LINKAT, uintptr(dest), uintptr(unsafe.Pointer(from)), uintptr(dest), uintptr(unsafe.Pointer(to)), 0x400, 0)
	if errno != 0 {
		return nil, errno
	}
	if e = syscall.Fsync(dest); e != nil {
		return nil, e
	}
	return document{"source_inventory_sha256": inv, "source_entry_count": len(rows), "artifact_sha256": hex.EncodeToString(h.Sum(nil)), "byte_length": st.Size()}, nil
}

func verifyVolumeTree(ctx context.Context, root int, source string, rows []captureVolumeEntry, expected string) error {
	// Linux may report identical ctime for writes within a clock tick.
	// Rehash the data and re-enumerate the directory names independently.
	observed, e := writeVolumeTree(ctx, root, rows, io.Discard)
	if e != nil {
		return e
	}
	if observed != expected {
		return captureVolumeChanged
	}
	current, e := captureVolumeList(ctx, root)
	if e != nil {
		return e
	}
	if !slices.Equal(current, rows) {
		return captureVolumeChanged
	}
	var s syscall.Stat_t
	if len(rows) == 0 || syscall.Lstat(source, &s) != nil || s.Dev != rows[0].dev || s.Ino != rows[0].ino {
		return captureVolumeChanged
	}
	return nil
}
