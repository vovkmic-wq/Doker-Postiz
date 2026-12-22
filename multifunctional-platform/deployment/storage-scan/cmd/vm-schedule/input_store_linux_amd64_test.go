package main

import (
	"errors"
	"os"
	"path/filepath"
	"syscall"
	"testing"
)

func TestStoreInputs(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("requires isolated Linux root for ownership checks")
	}
	for _, mode := range []string{"repeat", "partial", "extra", "swap_name", "job_link", "job_mode", "job_gid", "fail", "race", "tamper", "job_swap", "changed", "deleted", "unknown", "file_link", "hardlink", "dir_link", "file_gid", "file_mode", "dir_mode", "mount"} {
		t.Run(mode, func(t *testing.T) {
			must := func(e error) {
				t.Helper()
				if e != nil {
					t.Fatal(e)
				}
			}
			dir, e := os.MkdirTemp("/tmp", "store-inputs-")
			must(e)
			defer os.RemoveAll(dir)
			job := dir + "/job"
			must(os.Mkdir(job, 0700))
			inputs := job + "/inputs"
			payload := map[string][]byte{}
			for _, name := range inputStoreNames {
				payload[name] = []byte(name)
			}
			key := "capture.json"
			path := inputs + "/" + key
			switch mode {
			case "partial":
				delete(payload, key)
			case "extra":
				payload["extra"] = []byte("x")
			case "swap_name":
				delete(payload, key)
				payload["../escape"] = []byte("x")
			case "job_link":
				must(os.Rename(job, dir+"/old"))
				must(os.Symlink(dir+"/old", job))
			case "job_mode":
				must(os.Chmod(job, 0750))
			case "job_gid":
				must(os.Chown(job, 0, 10001))
			}
			calls := 0
			check := func() error {
				calls++
				if !switchAbsent(inputs) {
					t.Fatal("published before check")
				}
				switch mode {
				case "fail":
					return syscall.ENOSPC
				case "job_swap":
					must(os.Rename(job, dir+"/old"))
					must(os.Mkdir(job, 0700))
				case "race":
					must(os.Mkdir(inputs, 0700))
					must(os.WriteFile(inputs+"/marker", []byte("other"), 0600))
				case "tamper":
					paths, err := filepath.Glob(job + "/.inputs-*")
					must(err)
					if len(paths) != 1 {
						t.Fatal(paths)
					}
					must(os.WriteFile(paths[0]+"/"+key, []byte("different"), 0600))
				}
				return nil
			}
			err := storeInputs(job, payload, check)
			switch mode {
			case "partial", "extra", "swap_name", "job_link", "job_mode", "job_gid", "fail", "race", "tamper", "job_swap":
				if err == nil {
					t.Fatal("accepted invalid input")
				}
				if mode == "fail" && !errors.Is(err, syscall.ENOSPC) {
					t.Fatal(err)
				}
				if mode == "race" {
					b, e := os.ReadFile(inputs + "/marker")
					must(e)
					if string(b) != "other" {
						t.Fatal("overwritten")
					}
				} else if !switchAbsent(inputs) {
					t.Fatal("published")
				}
				return
			}
			must(err)
			a, e := os.Stat(path)
			must(e)
			switch mode {
			case "repeat":
				must(storeInputs(job, payload, check))
				b, e := os.Stat(path)
				must(e)
				if !os.SameFile(a, b) || calls != 1 {
					t.Fatal("rewritten")
				}
				return
			case "changed":
				payload[key] = []byte("different")
			case "deleted":
				must(os.Remove(path))
			case "unknown":
				must(os.WriteFile(inputs+"/other", []byte("other"), 0600))
			case "file_link":
				must(os.Rename(path, dir+"/copy"))
				must(os.Symlink(dir+"/copy", path))
			case "hardlink":
				must(os.Link(path, dir+"/copy"))
			case "dir_link":
				must(os.Rename(inputs, dir+"/copy"))
				must(os.Symlink(dir+"/copy", inputs))
			case "file_gid":
				must(os.Chown(path, 0, 10001))
			case "file_mode":
				must(os.Chmod(path, 0640))
			case "dir_mode":
				must(os.Chmod(inputs, 0750))
			case "mount":
				f, e := os.Open(job)
				must(e)
				defer f.Close()
				if checkInputDir(f, observerMountID(f)+"0", "inputs", nil, payload) == nil {
					t.Fatal("mount drift")
				}
				return
			}
			if storeInputs(job, payload, check) == nil || calls != 1 {
				t.Fatal("invalid replay")
			}
		})
	}
}
