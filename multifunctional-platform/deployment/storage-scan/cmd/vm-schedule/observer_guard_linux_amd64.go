package main

import (
	"errors"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

func observerRoom(fd int, softBytes, softInodes int64) func(int64, int64) error {
	return func(bytes, inodes int64) error {
		var st syscall.Statfs_t
		if err := syscall.Fstatfs(fd, &st); err != nil {
			return err
		}
		return observerCheckRoom(st, softBytes, softInodes, bytes, inodes)
	}
}

func observerCheckRoom(s syscall.Statfs_t, softBytes, softInodes, bytes, inodes int64) error {
	const readOnly = 1 // ST_RDONLY
	if softBytes < 0 || softInodes < 0 || bytes < 0 || inodes < 0 ||
		s.Flags&readOnly != 0 || s.Frsize <= 0 || s.Blocks == 0 || s.Blocks > math.MaxInt64/uint64(s.Frsize) ||
		s.Bavail > s.Bfree || s.Bfree > s.Blocks || s.Files == 0 || s.Files > math.MaxInt64 || s.Ffree > s.Files {
		return badRead
	}
	// Subtraction avoids overflowing a reservation plus its floor.
	if int64(s.Bavail)*s.Frsize-bytes < softBytes || int64(s.Ffree)-inodes < softInodes {
		return errors.New("ARCHIVE_RESERVE_LOW")
	}
	return nil
}

// Pin without opening devices. Resolve every component without following links.
func observerLockPin(path string) (*os.File, os.FileInfo, error) {
	const flags = 0x200000 | syscall.O_NOFOLLOW | syscall.O_CLOEXEC // Linux O_PATH
	if !filepath.IsAbs(path) || filepath.Clean(path) != path || path == "/" {
		return nil, nil, badRead
	}
	fd, err := syscall.Open("/", flags|syscall.O_DIRECTORY, 0)
	if err != nil {
		return nil, nil, err
	}
	for _, part := range strings.Split(path[1:], "/") {
		next, e := syscall.Openat(fd, part, flags, 0)
		syscall.Close(fd)
		if e != nil {
			return nil, nil, e
		}
		fd = next
	}
	f := os.NewFile(uintptr(fd), path)
	info, e := f.Stat()
	if e == nil {
		if s, ok := info.Sys().(*syscall.Stat_t); ok && info.Mode().IsRegular() && s.Mode&07777 == 0600 && s.Uid == 0 && s.Nlink == 1 {
			return f, info, nil
		}
	}
	f.Close()
	return nil, nil, badRead
}

func observerLock(path string) (*os.File, error) {
	pin, original, e := observerLockPin(path)
	if e != nil {
		return nil, e
	}
	defer pin.Close()
	f, e := os.Open(fmt.Sprintf("/proc/self/fd/%d", pin.Fd()))
	if e != nil {
		return nil, e
	}
	for attempt := 1; attempt <= 5; attempt++ {
		e = syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB)
		if e != syscall.EWOULDBLOCK || attempt == 5 {
			break
		}
		time.Sleep(250 * time.Millisecond)
	}
	if e != nil {
		f.Close()
		return nil, e
	}
	current, info, e := observerLockPin(path)
	if e != nil {
		f.Close()
		return nil, e
	}
	current.Close()
	if !os.SameFile(original, info) {
		f.Close()
		return nil, badRead
	}
	return f, nil
}
