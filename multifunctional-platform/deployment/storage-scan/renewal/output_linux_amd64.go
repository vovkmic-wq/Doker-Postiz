package renewal

import (
	"bytes"
	"crypto/x509"
	"encoding/base64"
	"encoding/pem"
	"io"
	"os"
	"strconv"
	"strings"
	"syscall"
	"unsafe"
)

// NextCheckpoint validates the VM bridge envelope before using any part of
// it as a path. Empty means the authenticated peer reported waiting.
func NextCheckpoint(raw []byte, policy string) (string, error) {
	d, e := bridge(raw)
	if e != nil || number(d["sequence"]) < 12 {
		return "", badTransfer
	}
	if d["state"] == "waiting" {
		return "", nil
	}
	docs, h := object(d["documents"]), object(d["sha256"])
	previous, _ := d["previous"].(string)
	if d["state"] != "ready" || !validPin.MatchString(previous) || len(docs) != len(required) || len(h) != len(required) || h["policy"] != policy {
		return "", badTransfer
	}
	var cp string
	for _, k := range required {
		text, _ := docs[k].(string)
		data, e := base64.StdEncoding.Strict().DecodeString(text)
		if e != nil || len(data) == 0 || digest(data) != h[k] {
			return "", badTransfer
		}
		if k == "backup" {
			cp, _ = decode(data)["checkpoint_id"].(string)
		}
	}
	if !checkpointName.MatchString(cp) {
		return "", badTransfer
	}
	return cp, nil
}

func (p Preparation) Store(folder string, out map[string][]byte) error {
	if len(out) != 13 {
		return badTransfer
	}
	der, err := x509.MarshalPKIXPublicKey(p.Trust.Owner)
	if err != nil {
		return err
	}
	files := map[string][]byte{"owner.pub.pem": pem.EncodeToMemory(&pem.Block{Type: "PUBLIC KEY", Bytes: der})}
	names := []string{"owner.pub.pem"}
	for _, k := range append(append([]string{}, required...), "owner_lock", "request", "renewal", "authority-job") {
		if len(out[k]) == 0 {
			return badTransfer
		}
		files[k+".json"] = out[k]
		names = append(names, k+".json")
	}
	return commitInputs(folder, names, files)
}

// Commit the job marker last. A partial set may only be completed with
// identical documents. A completed set may never be repaired in place.
func commitInputs(folder string, names []string, files map[string][]byte) error {
	fd, err := syscall.Open(folder, syscall.O_DIRECTORY|syscall.O_CLOEXEC|syscall.O_NOFOLLOW|syscall.O_RDONLY, 0)
	if err != nil {
		return err
	}
	dir := os.NewFile(uintptr(fd), folder)
	defer dir.Close()
	entries, err := dir.Readdirnames(-1)
	if err != nil {
		return err
	}
	present := map[string]bool{}
	for _, name := range entries {
		expected, ok := files[name]
		if !ok || name == names[len(names)-1] && len(entries) != len(files) {
			return badTransfer
		}
		if !sameInput(fd, name, expected) {
			return badTransfer
		}
		present[name] = true
	}
	for _, name := range names {
		if present[name] {
			continue
		}
		if name == "" || strings.Contains(name, "/") || name == "." || name == ".." {
			return badTransfer
		}
		if err := linkInput(fd, name, files[name]); err != nil {
			return err
		}
	}
	return dir.Sync()
}

func sameInput(dir int, name string, expected []byte) bool {
	fd, e := syscall.Openat(dir, name, syscall.O_RDONLY|syscall.O_CLOEXEC|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if e != nil {
		return false
	}
	f := os.NewFile(uintptr(fd), name)
	defer f.Close()
	var st syscall.Stat_t
	if syscall.Fstat(fd, &st) != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Mode&0077 != 0 || st.Size != int64(len(expected)) || st.Nlink != 1 || st.Uid != uint32(os.Geteuid()) {
		return false
	}
	b, e := io.ReadAll(io.LimitReader(f, st.Size+1))
	return e == nil && bytes.Equal(b, expected)
}

// An anonymous inode cannot leave an ambiguous staging file after SIGKILL.
func stageInput(dir int, data []byte) (*os.File, error) {
	const tmpfile = 0x410000 // O_TMPFILE on Linux amd64, including O_DIRECTORY.
	fd, e := syscall.Openat(dir, ".", tmpfile|syscall.O_WRONLY|syscall.O_CLOEXEC, 0600)
	if e != nil {
		return nil, e
	}
	f := os.NewFile(uintptr(fd), "anonymous-input")
	if _, e = f.Write(data); e == nil {
		e = f.Sync()
	}
	if e != nil {
		f.Close()
		return nil, e
	}
	return f, nil
}

// Probe the target filesystem before the first durable reservation.
func CheckOutput(folder string) error {
	fd, e := syscall.Open(folder, syscall.O_DIRECTORY|syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if e != nil {
		return e
	}
	defer syscall.Close(fd)
	f, e := stageInput(fd, []byte("check"))
	if e != nil {
		return e
	}
	return f.Close()
}

func linkInput(dir int, name string, data []byte) error {
	f, e := stageInput(dir, data)
	if e != nil {
		return e
	}
	defer f.Close()
	// Follow only our own fd, avoiding AT_EMPTY_PATH and CAP_DAC_READ_SEARCH.
	from, e := syscall.BytePtrFromString("/proc/self/fd/" + strconv.Itoa(int(f.Fd())))
	if e != nil {
		return e
	}
	to, e := syscall.BytePtrFromString(name)
	if e != nil {
		return e
	}
	const follow = 0x400 // AT_SYMLINK_FOLLOW; absolute source ignores olddirfd.
	_, _, errno := syscall.Syscall6(syscall.SYS_LINKAT, uintptr(dir), uintptr(unsafe.Pointer(from)), uintptr(dir), uintptr(unsafe.Pointer(to)), follow, 0)
	if errno != 0 {
		return errno
	}
	return syscall.Fsync(dir)
}
