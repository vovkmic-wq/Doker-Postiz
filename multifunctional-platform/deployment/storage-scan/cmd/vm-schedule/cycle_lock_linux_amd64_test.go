package main

import (
	"errors"
	"os"
	"syscall"
	"testing"
	"time"
)

func TestCycleLock(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("root ownership required")
	}
	for _, mode := range []string{"exclusive", "shared", "released", "replace", "move_parent", "missing", "symlink", "hardlink", "gid", "uid", "mode", "directory", "parent", "fifo"} {
		t.Run(mode, func(t *testing.T) {
			dir := t.TempDir()
			path := dir + "/cycle.lock"
			must := func(e error) {
				t.Helper()
				if e != nil {
					t.Fatal(e)
				}
			}
			must(os.Chmod(dir, 0700))
			create := func() { must(os.WriteFile(path, nil, 0600)) }
			create()
			switch mode {
			case "exclusive":
				release, e := lockCycle(dir)
				must(e)
				f, e := os.Open(path)
				must(e)
				defer f.Close()
				if syscall.Flock(int(f.Fd()), syscall.LOCK_SH|syscall.LOCK_NB) != syscall.EWOULDBLOCK {
					t.Fatal("shared auto admitted")
				}
				must(release())
				must(syscall.Flock(int(f.Fd()), syscall.LOCK_SH|syscall.LOCK_NB))
				return
			case "shared", "released", "replace", "move_parent":
				f, e := os.Open(path)
				must(e)
				defer f.Close()
				must(syscall.Flock(int(f.Fd()), syscall.LOCK_SH|syscall.LOCK_NB))
				n := 0
				release, e := lockCycleWait(dir, func(d time.Duration) {
					n++
					if d != 250*time.Millisecond {
						t.Fatal(d)
					}
					if n == 4 && mode != "shared" {
						if mode == "replace" {
							must(os.Rename(path, path+".old"))
							create()
						}
						if mode == "move_parent" {
							old := dir + ".old"
							must(os.Rename(dir, old))
							must(os.Mkdir(dir, 0700))
							must(os.Rename(old+"/cycle.lock", path))
							must(os.Remove(old))
						}
						must(syscall.Flock(int(f.Fd()), syscall.LOCK_UN))
					}
				})
				if n != 4 {
					t.Fatal(n)
				}
				if mode == "released" {
					must(e)
					must(release())
					return
				}
				if mode == "shared" && !errors.Is(e, syscall.EWOULDBLOCK) {
					t.Fatal(e)
				}
				if e == nil || release != nil {
					t.Fatal("invalid lock accepted")
				}
				must(syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB))
				return
			case "missing":
				must(os.Remove(path))
			case "symlink":
				must(os.Rename(path, path+".old"))
				must(os.Symlink(path+".old", path))
			case "hardlink":
				must(os.Link(path, path+".old"))
			case "uid":
				must(os.Chown(path, 1, 0))
			case "gid":
				must(os.Chown(path, 0, 1))
			case "mode":
				must(os.Chmod(path, 0640))
			case "directory":
				must(os.Remove(path))
				must(os.Mkdir(path, 0600))
			case "parent":
				must(os.Chmod(dir, 0750))
			case "fifo":
				must(os.Remove(path))
				must(syscall.Mkfifo(path, 0600))
			}
			if release, e := lockCycle(dir); e == nil || release != nil {
				t.Fatal("invalid path accepted")
			}
			if mode == "missing" {
				if _, e := os.Stat(path); !os.IsNotExist(e) {
					t.Fatal("unexpected creation")
				}
			}
		})
	}
}
