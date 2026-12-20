package main

import (
	"fmt"
	"os"
	"syscall"
	"time"
)

// Pin the directory and lock without opening a device or following links.
// Repeat the lookup from / after waiting: either name could have changed.
func cyclePin(dir string) (*os.File, os.FileInfo, os.FileInfo, error) {
	d, err := switchDir(dir, true)
	if err != nil {
		return nil, nil, nil, err
	}
	defer d.Close()
	parent, err := d.Stat()
	if err != nil {
		return nil, nil, nil, err
	}
	const oPath = 0x200000
	f, err := observerOpen(d, "cycle.lock", observerMountID(d), oPath)
	if err != nil {
		return nil, nil, nil, err
	}
	info, err := f.Stat()
	if err == nil && info.Mode().IsRegular() {
		st := info.Sys().(*syscall.Stat_t)
		if st.Uid == 0 && st.Gid == 0 && st.Mode&07777 == 0600 && st.Nlink == 1 {
			return f, parent, info, nil
		}
	}
	f.Close()
	return nil, nil, nil, badRead
}

func lockCycle(dir string) (func() error, error) {
	return lockCycleWait(dir, time.Sleep)
}

func lockCycleWait(dir string, wait func(time.Duration)) (func() error, error) {
	pin, parent, info, err := cyclePin(dir)
	if err != nil {
		return nil, err
	}
	defer pin.Close()
	f, err := os.Open(fmt.Sprintf("/proc/self/fd/%d", pin.Fd()))
	if err != nil {
		return nil, err
	}
	for attempt := 1; attempt <= 5; attempt++ {
		err = syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB)
		if err != syscall.EWOULDBLOCK || attempt == 5 {
			break
		}
		wait(250 * time.Millisecond)
	}
	if err != nil {
		f.Close()
		return nil, err
	}
	current, newParent, newInfo, err := cyclePin(dir)
	if err != nil {
		f.Close()
		return nil, err
	}
	defer current.Close()
	locked, err := f.Stat()
	mid := observerMountID(f)
	if err != nil || mid == "" || mid != observerMountID(pin) || mid != observerMountID(current) || !os.SameFile(parent, newParent) || !os.SameFile(info, newInfo) || !os.SameFile(locked, newInfo) {
		f.Close()
		return nil, badRead
	}
	// No descriptor is inherited by exec. Closing releases the advisory lock.
	return f.Close, nil
}
