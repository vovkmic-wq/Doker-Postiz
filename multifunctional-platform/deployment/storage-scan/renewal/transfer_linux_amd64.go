package renewal

import (
	"bytes"
	"compress/zlib"
	"encoding/base64"
	"errors"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"syscall"
	"unsafe"
)

var badTransfer = errors.New("RENEWAL_TRANSFER_INVALID")
var artifactName = regexp.MustCompile("^[a-z0-9-]+([.][a-z0-9-]+)+$")
var shaPattern = regexp.MustCompile("^[0-9a-f]{64}$")

type artifact struct {
	Name, Hash string
	Size       int64
}

func (a artifact) partial() string {
	return strings.TrimSuffix(a.Name, filepath.Ext(a.Name)) + ".partial"
}
func (a artifact) valid() bool {
	return artifactName.MatchString(a.Name) && len(a.Name) <= 240 && !strings.HasSuffix(a.Name, ".partial") && shaPattern.MatchString(a.Hash) && a.Size > 0 && a.Size <= 1<<30
}

func unpack(reply document, a artifact, offset int64) ([]byte, error) {
	n := number(reply["length"])
	if _, ok := reply["offset"]; !ok || reply["sha256"] != a.Hash || n <= 0 || n > min(4<<20, a.Size-offset) || offset < 0 {
		return nil, badTransfer
	}
	if string(canonical(reply["offset"])) != strconv.FormatInt(offset, 10) {
		return nil, badTransfer
	}
	text, _ := reply["data"].(string)
	if len(text) >= 800000 {
		return nil, badTransfer
	}
	raw, err := base64.StdEncoding.Strict().DecodeString(text)
	if err != nil || base64.StdEncoding.EncodeToString(raw) != text {
		return nil, badTransfer
	}
	src := bytes.NewReader(raw)
	reader, err := zlib.NewReader(src)
	if err != nil {
		return nil, badTransfer
	}
	body, err := io.ReadAll(io.LimitReader(reader, n+1))
	if closeErr := reader.Close(); err != nil || closeErr != nil || src.Len() != 0 || int64(len(body)) != n {
		return nil, badTransfer
	}
	return body, nil
}

// Linux amd64 renameat2 with RENAME_NOREPLACE. Never overwrite another writer.
func publishAt(dir int, from, to string) error {
	a, err := syscall.BytePtrFromString(from)
	if err != nil {
		return err
	}
	b, err := syscall.BytePtrFromString(to)
	if err != nil {
		return err
	}
	_, _, errno := syscall.Syscall6(316, uintptr(dir), uintptr(unsafe.Pointer(a)), uintptr(dir), uintptr(unsafe.Pointer(b)), 1, 0)
	if errno != 0 {
		return errno
	}
	return syscall.Fsync(dir)
}

func collect(dir *os.File, a artifact, read func(int64) (document, error)) error {
	if !a.valid() {
		return badTransfer
	}
	fd := int(dir.Fd())
	id := mount(fd)
	var ds syscall.Stat_t
	if id == "" || syscall.Fstat(fd, &ds) != nil || ds.Mode&0077 != 0 || ds.Uid != uint32(os.Geteuid()) {
		return badTransfer
	}
	final, err := syscall.Openat(fd, a.Name, syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_RDONLY|syscall.O_NONBLOCK, 0)
	if err == nil {
		syscall.Close(final)
		return checkFile(fd, ds.Dev, id, a.Name, a.Hash, a.Size)
	}
	if err != syscall.ENOENT {
		return badTransfer
	}
	tmp := a.partial()
	n, err := syscall.Openat(fd, tmp, syscall.O_WRONLY|syscall.O_CREAT|syscall.O_APPEND|syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_NONBLOCK, 0600)
	if err != nil {
		return err
	}
	out := os.NewFile(uintptr(n), tmp)
	defer out.Close()
	var st syscall.Stat_t
	if syscall.Flock(n, syscall.LOCK_EX|syscall.LOCK_NB) != nil || syscall.Fstat(n, &st) != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Mode&0077 != 0 || st.Uid != ds.Uid || st.Nlink != 1 || st.Size > a.Size || mount(n) != id {
		return badTransfer
	}
	for offset := st.Size; offset < a.Size; {
		reply, err := read(offset)
		if err != nil {
			return err
		}
		data, err := unpack(reply, a, offset)
		if err != nil {
			return err
		}
		if _, err = out.Write(data); err != nil {
			return err
		}
		offset += int64(len(data))
	}
	if err = out.Sync(); err != nil {
		return err
	}
	if err = checkFile(fd, ds.Dev, id, tmp, a.Hash, a.Size); err != nil {
		return err
	}
	return publishAt(fd, tmp, a.Name)
}
