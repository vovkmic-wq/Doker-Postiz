package main

import (
	"math"
	"os"
	"syscall"
	"testing"
	"time"
)

func TestObserverGuardRoom(t *testing.T) {
	s := syscall.Statfs_t{Blocks: 20, Bfree: 15, Bavail: 10, Frsize: 4096, Files: 40, Ffree: 20}
	if observerCheckRoom(s, 4096, 10, 9*4096, 10) != nil {
		t.Fatal("valid")
	}
	for _, v := range [][4]int64{{4097, 0, 9 * 4096, 0}, {0, 11, 0, 10}, {1, 1, math.MaxInt64, 1}, {0, 1, 0, math.MaxInt64}} {
		if err := observerCheckRoom(s, v[0], v[1], v[2], v[3]); err == nil || err.Error() != "ARCHIVE_RESERVE_LOW" {
			t.Fatal(v, err)
		}
	}
	for _, v := range [][4]int64{{-1, 0, 0, 0}, {0, -1, 0, 0}, {0, 0, -1, 0}, {0, 0, 0, -1}} {
		if observerCheckRoom(s, v[0], v[1], v[2], v[3]) == nil {
			t.Fatal(v)
		}
	}
	for _, mutate := range []func(*syscall.Statfs_t){
		func(x *syscall.Statfs_t) { x.Blocks = math.MaxUint64 },
		func(x *syscall.Statfs_t) { x.Bavail = 16 },
		func(x *syscall.Statfs_t) { x.Frsize = 0 },
		func(x *syscall.Statfs_t) { x.Ffree = 41 },
		func(x *syscall.Statfs_t) { x.Flags = 1 },
	} {
		x := s
		mutate(&x)
		if observerCheckRoom(x, 0, 0, 0, 0) == nil {
			t.Fatal(x)
		}
	}
	f, e := os.Open(t.TempDir())
	if e != nil {
		t.Fatal(e)
	}
	room := observerRoom(int(f.Fd()), 1, 1)
	if e = room(0, 0); e != nil {
		t.Fatal(e)
	}
	f.Close()
	if room(0, 0) == nil {
		t.Fatal("cached result")
	}
}
func TestObserverGuardLock(t *testing.T) {
	d := t.TempDir()
	path := d + "/lock"
	check := func(e error) {
		t.Helper()
		if e != nil {
			t.Fatal(e)
		}
	}
	reject := func(p string) {
		t.Helper()
		if f, e := observerLock(p); e == nil {
			f.Close()
			t.Fatal(p)
		}
	}
	reject(path)
	check(os.WriteFile(path, nil, 0600))
	if os.Geteuid() != 0 {
		reject(path)
		return
	}
	check(os.Symlink(path, d+"/link"))
	reject(d + "/link")
	check(os.Symlink(d, d+"/parent"))
	reject(d + "/parent/lock")
	check(syscall.Mkfifo(d+"/fifo", 0600))
	reject(d + "/fifo")
	reject(d)
	check(os.Link(path, d+"/hard"))
	reject(path)
	check(os.Remove(d + "/hard"))
	check(os.Chmod(path, 0644))
	reject(path)
	check(os.Chmod(path, 0600))
	check(os.Chown(path, 65534, 0))
	reject(path)
	check(os.Chown(path, 0, 0))
	held, e := observerLock(path)
	check(e)
	start := time.Now()
	_, e = observerLock(path)
	if e != syscall.EWOULDBLOCK || time.Since(start) < time.Second {
		t.Fatalf("busy %v", e)
	}
	time.AfterFunc(100*time.Millisecond, func() { held.Close() })
	next, e := observerLock(path)
	check(e)
	done := make(chan error, 1)
	time.AfterFunc(100*time.Millisecond, func() {
		e := os.Rename(path, d+"/old")
		if e == nil {
			e = os.WriteFile(path, nil, 0600)
		}
		next.Close()
		done <- e
	})
	reject(path)
	check(<-done)
	old, e := observerLock(d + "/old")
	check(e)
	old.Close()
}
