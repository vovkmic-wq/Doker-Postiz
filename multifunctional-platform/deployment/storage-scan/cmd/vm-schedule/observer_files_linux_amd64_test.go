package main

import (
	"errors"
	"fmt"
	"os"
	"strconv"
	"syscall"
	"testing"
)

func TestObserverFiles(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("requires isolated Linux root for chown")
	}
	for _, mode := range []string{"success", "source_symlink", "hardlink", "target_link", "wrong_hash", "wrong_size", "no_space", "late_space", "recheck", "race", "tamper", "mode", "missing", "extra", "target_hardlink", "target_symlink", "dir_mode", "mount", "late_change"} {
		t.Run(mode, func(t *testing.T) {
			must := func(e error) {
				t.Helper()
				if e != nil {
					t.Fatal(e)
				}
			}
			dir, e := os.MkdirTemp("/tmp", "observer-files-")
			must(e)
			defer os.RemoveAll(dir)
			root, e := os.Open(dir)
			must(e)
			defer root.Close()
			cp := "news-vm113-5117c74e200f"
			src, dst := dir+"/"+cp, dir+"/observer-"+cp
			must(os.Mkdir(src, 0700))
			var rows []observerRow
			var total int64
			for i := 0; i < 14; i++ {
				name := "file-" + strconv.Itoa(i)
				data := []byte("checked " + name)
				must(os.WriteFile(src+"/"+name, data, 0600))
				rows = append(rows, observerRow{ID: name, Artifact: name, Size: int64(len(data)), Hash: sum(data)})
				total += int64(len(data)) + 4096
			}
			if e = observerFiles(root, cp, rows, true, nil, nil); !errors.Is(e, syscall.ENOENT) {
				t.Fatal(e)
			}
			f := "/file-0"
			switch mode {
			case "source_symlink":
				must(os.Rename(src+f, dir+"/copy"))
				must(os.Symlink(dir+"/copy", src+f))
			case "hardlink":
				must(os.Link(src+f, dir+"/copy"))
			case "target_link":
				must(os.Symlink(src, dst))
			case "wrong_hash":
				rows[1].Hash = rows[0].Hash
			case "wrong_size":
				rows[1].Size++
			case "mount":
				mount := observerMountID(root)
				if mount == "" {
					t.Fatal("mount")
				}
				if _, err := observerOpen(root, cp, mount+"0", syscall.O_DIRECTORY); err == nil {
					t.Fatal("mount drift")
				}
				return
			}
			calls := 0
			room := func(n, i int64) error {
				calls++
				if mode == "no_space" && calls == 4 || mode == "late_space" && n == 0 {
					return syscall.ENOSPC
				}
				if mode == "success" {
					if calls == 1 && (n != total || i != 32) || calls > 1 && calls <= 15 && (n != rows[calls-2].Size+4096 || i != 2) || calls == 16 && (n != 0 || i != 0) {
						t.Fatal(calls, n, i)
					}
				}
				return nil
			}
			check := func() error {
				if calls != 16 {
					t.Fatal(calls)
				}
				if mode == "late_change" {
					dirs, e := os.ReadDir(dir)
					must(e)
					for _, d := range dirs {
						if d.Name() != cp {
							must(os.WriteFile(dir+"/"+d.Name()+f, []byte("modified"), 0440))
						}
					}
				}
				if mode == "recheck" {
					return fmt.Errorf("changed")
				}
				if mode == "race" {
					must(os.Mkdir(dst, 0750))
					must(os.WriteFile(dst+"/sentinel", []byte("other"), 0600))
				}
				return nil
			}
			e = observerFiles(root, cp, rows, false, room, check)
			switch mode {
			case "success", "tamper", "mode", "missing", "extra", "target_hardlink", "target_symlink", "dir_mode":
				must(e)
			default:
				if e == nil {
					t.Fatal("accepted")
				}
				if mode == "race" {
					data, err := os.ReadFile(dst + "/sentinel")
					must(err)
					if string(data) != "other" {
						t.Fatal("overwritten")
					}
				} else if mode != "target_link" && !switchAbsent(dst) {
					t.Fatal("unexpected output")
				}
				return
			}
			before, e := os.Stat(dst + f)
			must(e)
			switch mode {
			case "tamper":
				must(os.WriteFile(dst+f, []byte("changed file-0"), 0440))
			case "mode":
				must(os.Chmod(dst+f, 0640))
			case "dir_mode":
				must(os.Chmod(dst, 0755))
			case "missing":
				must(os.Remove(dst + f))
			case "extra":
				must(os.WriteFile(dst+"/extra", []byte("other"), 0600))
			case "target_hardlink":
				must(os.Link(dst+f, dir+"/copy"))
			case "target_symlink":
				must(os.Remove(dst + f))
				must(os.Symlink(src+f, dst+f))
			}
			for _, verify := range []bool{true, false} {
				err := observerFiles(root, cp, rows, verify, nil, nil)
				if mode == "success" {
					must(err)
					after, e := os.Stat(dst + f)
					must(e)
					if !os.SameFile(before, after) {
						t.Fatal("overwritten")
					}
				} else if err == nil {
					t.Fatal("invalid replay accepted")
				}
			}
		})
	}
}
