package main

import (
	"context"
	"errors"
	"news113/storage-scan/renewal"
	"os"
	"strings"
	"syscall"
	"time"
)

var errObserverTimeout = errors.New("CAPTURE_OBSERVER_LOCK_WAIT_EXPIRED")
var errObserverChanged = errors.New("CAPTURE_OBSERVER_LOCK_BINDING_CHANGED")

func captureObserver(ctx context.Context, h renewal.VMHost, fn func(func() error) error) error {
	return holdCaptureObserver(ctx, rootPath+"/admission", h, 10001, 10001, 120*time.Second, fn)
}

func holdCaptureObserver(ctx context.Context, path string, h renewal.VMHost, uid, gid uint32, timeout time.Duration, fn func(func() error) error) (out error) {
	var held *os.File
	defer func() {
		if held != nil {
			held.Close()
		}
	}()
	open := func() (*os.File, error) {
		boot, err := os.ReadFile("/proc/sys/kernel/random/boot_id")
		if err != nil || strings.TrimSpace(string(boot)) != h.Boot {
			return nil, errObserverChanged
		}
		dir, err := switchDir(path, false)
		if err != nil {
			return nil, errObserverChanged
		}
		defer dir.Close()
		var st syscall.Stat_t
		valid := func(fd int, pin [2]uint64, mode uint32) bool {
			return syscall.Fstat(fd, &st) == nil && st.Uid == uid && st.Gid == gid && st.Mode == mode && pin == [2]uint64{st.Dev, st.Ino}
		}
		if !valid(int(dir.Fd()), h.Directory, syscall.S_IFDIR|0700) {
			return nil, errObserverChanged
		}
		fd, err := syscall.Openat(int(dir.Fd()), ".observation-cycle.lock", switchFlags|syscall.O_RDWR, 0)
		if err != nil {
			return nil, errObserverChanged
		}
		if !valid(fd, h.Lock, syscall.S_IFREG|0600) || st.Nlink != 1 {
			syscall.Close(fd)
			return nil, errObserverChanged
		}
		return os.NewFile(uintptr(fd), "observer"), nil
	}
	check := func() error {
		f, e := open()
		if e != nil {
			return e
		}
		return f.Close()
	}
	err := renewal.WaitForRestore(ctx, timeout, func(context.Context) (bool, error) {
		f, e := open()
		if e != nil {
			return false, e
		}
		if e = syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); e != nil {
			f.Close()
			if e == syscall.EWOULDBLOCK {
				return false, nil
			}
			return false, e
		}
		held = f
		return true, nil
	})
	if err == renewal.ErrRestoreNotReady {
		return errObserverTimeout
	}
	if err != nil {
		return err
	}
	if err = check(); err != nil {
		return err
	}
	if err = ctx.Err(); err != nil {
		return err
	}
	// Never retry a callback, even when it reports contention or loses its reply.
	defer func() { out = errors.Join(out, check()) }()
	return fn(check)
}
