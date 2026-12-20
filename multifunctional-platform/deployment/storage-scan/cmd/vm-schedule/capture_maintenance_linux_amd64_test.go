package main

import (
	"bytes"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
)

func TestCaptureMaintenance(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("requires root to model archive ownership")
	}
	const cp = "news-vm113-111122223333"
	evidence := []byte(`{"checkpoint_id":"news-vm113-111122223333","fence_id":"fence-news-vm113-111122223333","instance_id":"news-ru-production-vm113","profile":"news","schema":"storage-checkpoint-capture-evidence-v2","state":"captured_unsigned"}`)
	for _, mode := range []string{"ok", "badcp", "busy", "dir_mode", "dir_group", "symlink_root", "symlink_lock", "hardlink", "mode", "owner", "fifo", "reserved", "swap_root", "swap_lock", "swap_folder", "chmod", "unknown", "existing", "invalid", "other", "trailing"} {
		t.Run(mode, func(t *testing.T) {
			must := func(e error) {
				t.Helper()
				if e != nil {
					t.Fatal(e)
				}
			}
			root := filepath.Join(t.TempDir(), "archive")
			makeRoot := func() { must(os.Mkdir(root, 0750)); must(os.Chown(root, 0, 10001)); must(os.Chmod(root, 0750)) }
			makeRoot()
			lock := root + "/" + captureLockName
			folder := root + "/" + cp
			receipt := folder + "/capture.json"
			createLock := func() { must(os.WriteFile(lock, nil, 0600)) }
			target := cp
			switch mode {
			case "badcp":
				target = "../other"
			case "busy":
				createLock()
				f, e := os.Open(lock)
				must(e)
				defer f.Close()
				must(syscall.Flock(int(f.Fd()), syscall.LOCK_SH|syscall.LOCK_NB))
			case "dir_mode":
				must(os.Chmod(root, 0770))
			case "dir_group":
				must(os.Chown(root, 0, 0))
			case "symlink_root":
				must(os.Rename(root, root+".old"))
				must(os.Symlink(root+".old", root))
			case "symlink_lock":
				must(os.Symlink("missing", lock))
			case "hardlink":
				createLock()
				must(os.Link(lock, lock+".copy"))
			case "mode":
				createLock()
				must(os.Chmod(lock, 0644))
			case "owner":
				createLock()
				must(os.Chown(lock, 1, 1))
			case "fifo":
				must(syscall.Mkfifo(lock, 0600))
			case "reserved":
				must(os.Mkdir(folder, 0700))
			}
			calls := 0
			unknown := errors.New("restoration unknown")
			e := captureArchiveAt(root, target, func(check func() error) ([]byte, error) {
				calls++
				must(check())
				if _, e := os.Lstat(receipt); !errors.Is(e, os.ErrNotExist) {
					t.Fatal("premature receipt")
				}
				f, e := os.Open(lock)
				must(e)
				defer f.Close()
				if e = syscall.Flock(int(f.Fd()), syscall.LOCK_SH|syscall.LOCK_NB); e != syscall.EWOULDBLOCK {
					t.Fatal("lock not held")
				}
				switch mode {
				case "swap_root":
					must(os.Rename(root, root+".old"))
					makeRoot()
				case "swap_lock":
					must(os.Rename(lock, lock+".old"))
					createLock()
				case "swap_folder":
					must(os.Rename(folder, folder+".old"))
					must(os.Mkdir(folder, 0700))
				case "chmod":
					must(os.Chmod(folder, 0755))
				case "unknown":
					must(os.WriteFile(folder+"/partial", []byte("partial"), 0600))
					return evidence, unknown
				case "existing":
					must(os.WriteFile(receipt, []byte("original"), 0600))
					return evidence, nil
				case "invalid":
					return []byte("bad"), nil
				case "other":
					return bytes.ReplaceAll(evidence, []byte(cp), []byte("news-vm113-111122223344")), nil
				case "trailing":
					return append(bytes.Clone(evidence), '\n'), nil
				case "ok":
					return evidence, nil
				default:
					t.Fatal("unexpected capture")
				}
				if check() == nil {
					t.Fatal("undetected identity drift")
				}
				return evidence, nil
			})
			if calls > 1 || (e == nil) != (mode == "ok") {
				t.Fatal(e, calls)
			}
			if mode == "busy" && (e.Error() != "STORAGE_CAPTURE_LOCK_BUSY" || !switchAbsent(folder)) {
				t.Fatal(e)
			}
			if mode == "ok" || mode == "unknown" || mode == "existing" {
				if calls != 1 {
					t.Fatal("missing callback")
				}
				st, err := os.Stat(lock)
				must(err)
				if err = captureArchiveAt(root, cp, func(func() error) ([]byte, error) { t.Fatal("retry"); return nil, nil }); err == nil || !strings.Contains(err.Error(), "ALREADY_EXISTS") {
					t.Fatal(err)
				}
				st2, err := os.Stat(lock)
				must(err)
				if !os.SameFile(st, st2) {
					t.Fatal("lock replaced")
				}
				if mode == "unknown" {
					b, err := os.ReadFile(folder + "/partial")
					must(err)
					if !errors.Is(e, unknown) || string(b) != "partial" || !switchAbsent(receipt) {
						t.Fatal("lost partial")
					}
					return
				}
				b, err := os.ReadFile(receipt)
				must(err)
				st, err = os.Stat(receipt)
				must(err)
				if st.Mode().Perm() != 0600 || mode == "existing" && string(b) != "original" || mode == "ok" && !bytes.Equal(b, evidence) {
					t.Fatal("receipt mismatch")
				}
			} else if !switchAbsent(receipt) {
				t.Fatal("unexpected receipt")
			}
		})
	}
}
