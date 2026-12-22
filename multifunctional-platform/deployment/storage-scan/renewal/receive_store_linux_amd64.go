package renewal

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"io"
	"os"
	"syscall"
)

const receivedName = "signed-next"
const receivedFlags = syscall.O_CLOEXEC | syscall.O_NOFOLLOW | syscall.O_NONBLOCK

func receivedDir(parent int, name string) (*os.File, error) {
	fd, e := syscall.Openat(parent, name, receivedFlags|syscall.O_RDONLY|syscall.O_DIRECTORY, 0)
	if e != nil {
		return nil, e
	}
	f := os.NewFile(uintptr(fd), name)
	var st syscall.Stat_t
	mid := mount(parent)
	if mid == "" || mid != mount(fd) || syscall.Fstat(fd, &st) != nil || st.Mode&0077 != 0 || st.Uid != uint32(os.Geteuid()) {
		f.Close()
		return nil, badStage
	}
	return f, nil
}

func receivedFile(dir int, name string, data []byte, write bool) error {
	flags := receivedFlags | syscall.O_RDONLY
	if write {
		flags = receivedFlags | syscall.O_WRONLY | syscall.O_CREAT | syscall.O_EXCL
	}
	fd, e := syscall.Openat(dir, name, flags, 0600)
	if e != nil {
		return e
	}
	f := os.NewFile(uintptr(fd), name)
	defer f.Close()
	var st, end syscall.Stat_t
	if syscall.Fstat(fd, &st) != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Uid != uint32(os.Geteuid()) || st.Mode&0077 != 0 || st.Nlink != 1 || mount(fd) != mount(dir) {
		return badStage
	}
	if write {
		if _, e = f.Write(data); e != nil {
			return e
		}
		return f.Sync()
	}
	if st.Size != int64(len(data)) {
		return badStage
	}
	got, e := io.ReadAll(io.LimitReader(f, int64(len(data))+1))
	if e != nil || !bytes.Equal(got, data) || syscall.Fstat(fd, &end) != nil || st.Ctim != end.Ctim || st.Mtim != end.Mtim || end.Nlink != 1 {
		return badStage
	}
	return nil
}

func checkReceived(parent int, name string, dir *os.File, files map[string][]byte) error {
	fd := int(dir.Fd())
	var before, after syscall.Stat_t
	if syscall.Fstat(fd, &before) != nil {
		return badStage
	}
	entries, e := dir.Readdirnames(len(stageNames) + 1)
	if e != nil || len(entries) != len(stageNames) {
		return badStage
	}
	for _, k := range stageNames {
		if receivedFile(fd, k+".json", files[k], false) != nil {
			return badStage
		}
	}
	current, e := receivedDir(parent, name)
	if e != nil {
		return badStage
	}
	defer current.Close()
	if syscall.Fstat(int(current.Fd()), &after) != nil || before.Dev != after.Dev || before.Ino != after.Ino || before.Ctim != after.Ctim || before.Mtim != after.Mtim {
		return badStage
	}
	return dir.Sync()
}

// StoreReceived requires a locked, trusted job directory and a verified stage.
// Only signed-next is visible to consumers. Never reuse or remove a partial
// private directory after a crash. A lost acknowledgement permits exact replay.
func StoreReceived(job *os.File, files map[string][]byte) error {
	if job == nil || len(files) != len(stageNames) {
		return badStage
	}
	for _, k := range stageNames {
		if len(files[k]) == 0 || len(files[k]) > 32768 {
			return badStage
		}
	}
	parent := int(job.Fd())
	existing, e := receivedDir(parent, receivedName)
	if e == nil {
		defer existing.Close()
		if checkReceived(parent, receivedName, existing, files) != nil {
			return badStage
		}
		return job.Sync()
	}
	if e != syscall.ENOENT {
		return e
	}
	var nonce [16]byte
	if _, e = rand.Read(nonce[:]); e != nil {
		return e
	}
	temp := ".receive-" + hex.EncodeToString(nonce[:])
	if e = syscall.Mkdirat(parent, temp, 0700); e != nil {
		return e
	}
	dir, e := receivedDir(parent, temp)
	if e != nil {
		return e
	}
	defer dir.Close()
	for _, k := range stageNames {
		if e = receivedFile(int(dir.Fd()), k+".json", files[k], true); e != nil {
			return e
		}
	}
	if e = checkReceived(parent, temp, dir, files); e != nil {
		return e
	}
	if e = publishAt(parent, temp, receivedName); e != nil {
		if e == syscall.EEXIST {
			return badStage
		}
		return ErrStageUnknown
	}
	installed, e := receivedDir(parent, receivedName)
	if e != nil {
		return ErrStageUnknown
	}
	defer installed.Close()
	a, e1 := dir.Stat()
	b, e2 := installed.Stat()
	if e1 != nil || e2 != nil || !os.SameFile(a, b) || checkReceived(parent, receivedName, installed, files) != nil {
		return ErrStageUnknown
	}
	return nil
}
