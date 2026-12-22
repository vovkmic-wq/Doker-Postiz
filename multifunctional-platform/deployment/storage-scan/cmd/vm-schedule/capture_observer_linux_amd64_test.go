package main

import (
	"context"
	"errors"
	"news113/storage-scan/renewal"
	"os"
	"strings"
	"syscall"
	"testing"
	"time"
)

func TestCaptureObserver(t *testing.T) {
	dir := t.TempDir()
	path := dir + "/.observation-cycle.lock"
	must := func(e error) {
		if e != nil {
			t.Fatal(e)
		}
	}
	must(os.Chmod(dir, 0700))
	must(os.WriteFile(path, nil, 0600))
	pin := func(p string) [2]uint64 {
		var st syscall.Stat_t
		must(syscall.Stat(p, &st))
		return [2]uint64{st.Dev, st.Ino}
	}
	b, e := os.ReadFile("/proc/sys/kernel/random/boot_id")
	must(e)
	h := renewal.VMHost{Boot: strings.TrimSpace(string(b)), Directory: pin(dir), Lock: pin(path)}
	run := func(ctx context.Context, fn func(func() error) error) error {
		return holdCaptureObserver(ctx, dir, h, uint32(os.Getuid()), uint32(os.Getgid()), 100*time.Millisecond, fn)
	}
	unexpected := func(func() error) error { t.Fatal("unexpected capture"); return nil }
	ctx, cancel := context.WithCancel(t.Context())
	cancel()
	if run(ctx, unexpected) != context.Canceled {
		t.Fatal("cancel")
	}
	f, e := os.Open(path)
	must(e)
	defer f.Close()
	lock := func() error { return syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB) }
	unlock := func() { must(syscall.Flock(int(f.Fd()), syscall.LOCK_UN)) }
	must(lock())
	if run(t.Context(), unexpected) != errObserverTimeout {
		t.Fatal("busy")
	}
	unlock()
	calls := 0
	e = run(t.Context(), func(check func() error) error {
		calls++
		must(check())
		if lock() != syscall.EWOULDBLOCK {
			t.Fatal("not held")
		}
		return syscall.EWOULDBLOCK
	})
	if calls != 1 || !errors.Is(e, syscall.EWOULDBLOCK) {
		t.Fatal(calls, e)
	}
	must(lock())
	unlock()
	must(os.Link(path, path+".link"))
	if run(t.Context(), unexpected) != errObserverChanged {
		t.Fatal("link")
	}
	must(os.Remove(path + ".link"))
	e = run(t.Context(), func(check func() error) error {
		must(os.Rename(path, path+".old"))
		must(os.WriteFile(path, nil, 0600))
		if check() != errObserverChanged {
			t.Fatal("identity")
		}
		return nil
	})
	if !errors.Is(e, errObserverChanged) {
		t.Fatal(e)
	}
	must(lock())
	unlock()
}
