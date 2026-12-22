package main

import (
	"bytes"
	"errors"
	"io"
	"os"
	"syscall"
)

var inputStoreInvalid = errors.New("NEWS_INPUT_STORE_INVALID")
var inputStoreNames = [...]string{"backup.json", "restore.json", "capture.json", "policy.json", "roster.json", "capture_plan.json", "deployment.json", "source_runtime.json", "restored_runtime.json", "manifest.json"}

func checkInputDir(root *os.File, mid, name string, expected *os.File, payload map[string][]byte) error {
	dir, e := observerOpen(root, name, mid, syscall.O_DIRECTORY)
	if e != nil {
		return e
	}
	defer dir.Close()
	var before, after syscall.Stat_t
	if syscall.Fstat(int(dir.Fd()), &before) != nil || before.Mode&07777 != 0700 || before.Uid != 0 || before.Gid != 0 {
		return inputStoreInvalid
	}
	if expected != nil {
		a, ea := expected.Stat()
		b, eb := dir.Stat()
		if ea != nil || eb != nil || !os.SameFile(a, b) {
			return inputStoreInvalid
		}
	}
	entries, e := dir.Readdirnames(len(inputStoreNames) + 1)
	if e != nil || len(entries) != len(inputStoreNames) {
		return inputStoreInvalid
	}
	for _, k := range inputStoreNames {
		f, e := observerOpen(dir, k, mid, syscall.O_RDONLY)
		if e != nil {
			return inputStoreInvalid
		}
		defer f.Close()
		var st, end syscall.Stat_t
		if syscall.Fstat(int(f.Fd()), &st) != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Mode&07777 != 0600 || st.Uid != 0 || st.Gid != 0 || st.Nlink != 1 || st.Size != int64(len(payload[k])) {
			return inputStoreInvalid
		}
		b, e := io.ReadAll(io.LimitReader(f, st.Size+1))
		if e != nil || !bytes.Equal(b, payload[k]) || syscall.Fstat(int(f.Fd()), &end) != nil || st.Ctim != end.Ctim || st.Mtim != end.Mtim {
			return inputStoreInvalid
		}
	}
	current, e := observerOpen(root, name, mid, syscall.O_DIRECTORY)
	if e != nil {
		return inputStoreInvalid
	}
	defer current.Close()
	if syscall.Fstat(int(current.Fd()), &after) != nil || before.Ino != after.Ino || before.Dev != after.Dev || before.Ctim != after.Ctim || before.Mtim != after.Mtim {
		return inputStoreInvalid
	}
	return nil
}

// Preserve failed staging directories as evidence. Consumers only read inputs.
func storeInputs(job string, payload map[string][]byte, recheck func() error) error {
	if len(payload) != len(inputStoreNames) {
		return inputStoreInvalid
	}
	for _, k := range inputStoreNames {
		if len(payload[k]) == 0 || len(payload[k]) > 16<<20 {
			return inputStoreInvalid
		}
	}
	root, e := switchDir(job, true)
	if e != nil {
		return e
	}
	defer root.Close()
	mid := observerMountID(root)
	validRoot := func() bool {
		fd, err := syscall.Openat(int(root.Fd()), "..", switchFlags|syscall.O_DIRECTORY, 0)
		if err != nil {
			return false
		}
		parent := os.NewFile(uintptr(fd), "..")
		defer parent.Close()
		cur, err := switchDir(job, true)
		if err != nil {
			return false
		}
		defer cur.Close()
		a, ea := cur.Stat()
		b, eb := root.Stat()
		return mid != "" && observerMountID(parent) == mid && observerMountID(cur) == mid && ea == nil && eb == nil && os.SameFile(a, b)
	}
	if !validRoot() {
		return inputStoreInvalid
	}
	e = checkInputDir(root, mid, "inputs", nil, payload)
	if e == nil {
		if !validRoot() {
			return inputStoreInvalid
		}
		return root.Sync()
	}
	if e != syscall.ENOENT {
		return e
	}
	if recheck == nil {
		return inputStoreInvalid
	}
	tmp := ".inputs-" + switchToken()
	if e = syscall.Mkdirat(int(root.Fd()), tmp, 0700); e != nil {
		return e
	}
	dir, e := observerOpen(root, tmp, mid, syscall.O_DIRECTORY)
	if e != nil {
		return e
	}
	defer dir.Close()
	for _, k := range inputStoreNames {
		if e = switchWrite(dir, k, payload[k], true); e != nil {
			return e
		}
	}
	if e = dir.Sync(); e != nil {
		return e
	}
	if e = recheck(); e != nil {
		return e
	}
	if !validRoot() || checkInputDir(root, mid, tmp, dir, payload) != nil {
		return inputStoreInvalid
	}
	if e = switchRename(root, tmp, "inputs"); e != nil {
		return e
	}
	if !validRoot() {
		return inputStoreInvalid
	}
	return checkInputDir(root, mid, "inputs", dir, payload)
}
