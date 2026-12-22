package main

import (
	"bytes"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"testing"
)

func TestSwitchJournal(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("requires isolated Linux root for production uid/gid")
	}
	for _, mode := range []string{"success", "stop0", "stop1", "stop2", "stop3", "damaged", "foreign", "hardlink", "link", "mode", "extra", "bad_manifest", "parent_link", "old_changed", "pending_link", "collision"} {
		t.Run(mode, func(t *testing.T) {
			must := func(e error) {
				t.Helper()
				if e != nil {
					t.Fatal(e)
				}
			}
			dir, e := os.MkdirTemp("/tmp", "vm113-journal-")
			must(e)
			defer os.RemoveAll(dir)
			folder := filepath.Join(dir, "journal")
			must(os.Mkdir(folder, 0700))
			paths := []string{dir + "/one", dir + "/two", dir + "/three"}
			old := [][]byte{[]byte("a"), []byte("b"), []byte("c")}
			next := [][]byte{[]byte("x"), []byte("y"), []byte("z")}
			for i, p := range paths {
				must(os.WriteFile(p, old[i], 0640))
				must(os.Chown(p, 0, 10001))
				must(os.Chmod(p, 0640))
			}
			pending := folder + "/pending-switch"
			done := folder + "/before-" + sum(next[2])
			if ok, e := recoverSwitch(folder, paths); ok || e != nil {
				t.Fatal(ok, e)
			}
			if mode == "success" {
				must(installSwitch(folder, paths, old, next))
				must(journalCheck(paths, next))
				for i := range paths {
					b, e := os.ReadFile(done + "/" + strconv.Itoa(i))
					must(e)
					if !bytes.Equal(b, old[i]) {
						t.Fatal(i)
					}
				}
				if !switchAbsent(pending) {
					t.Fatal("pending")
				}
				return
			}
			if mode == "pending_link" || mode == "parent_link" || mode == "collision" || mode == "old_changed" {
				switch mode {
				case "pending_link":
					must(os.Symlink(dir, pending))
				case "parent_link":
					must(os.Symlink(dir, dir+"/alias"))
					paths[2] = dir + "/alias/three"
				case "collision":
					must(os.Mkdir(done, 0700))
				case "old_changed":
					old[2] = []byte("different")
				}
				if installSwitch(folder, paths, old, next) == nil {
					t.Fatal("accepted")
				}
				for i, p := range paths {
					b, e := os.ReadFile(p)
					must(e)
					if bytes.Equal(b, next[i]) {
						t.Fatal(i)
					}
				}
				return
			}
			stop := 3
			if len(mode) == 5 && mode[:4] == "stop" {
				stop = int(mode[4] - '0')
			}
			crash := errors.New("simulated power loss")
			err := switchInstall(folder, paths, old, next, func(i int) error {
				if i == stop {
					return crash
				}
				return nil
			})
			if err != crash {
				t.Fatal(err)
			}
			if mode[:4] == "stop" {
				if ok, e := recoverSwitch(folder, paths); !ok || e != nil {
					t.Fatal(ok, e)
				}
				must(journalCheck(paths, old))
				entries, e := os.ReadDir(folder)
				must(e)
				if len(entries) != 1 || !regexp.MustCompile("^interrupted-[0-9a-f]{32}$").MatchString(entries[0].Name()) {
					t.Fatal(entries)
				}
				if ok, e := recoverSwitch(folder, paths); ok || e != nil {
					t.Fatal(ok, e)
				}
				return
			}
			switch mode {
			case "damaged":
				must(os.WriteFile(pending+"/0", []byte("bad"), 0600))
			case "foreign":
				must(os.WriteFile(paths[0], []byte("bad"), 0640))
			case "hardlink":
				must(os.Link(pending+"/0", dir+"/alias"))
			case "link":
				must(os.Rename(paths[0], dir+"/alias"))
				must(os.Symlink(dir+"/alias", paths[0]))
			case "mode":
				must(os.Chmod(pending+"/0", 0644))
			case "extra":
				must(os.WriteFile(pending+"/other", []byte("extra"), 0600))
			case "bad_manifest":
				must(os.WriteFile(pending+"/manifest", []byte("[]"), 0600))
			}
			if ok, e := recoverSwitch(folder, paths); ok || e == nil {
				t.Fatal(ok, e)
			}
			if switchAbsent(pending) {
				t.Fatal("lost journal")
			}
			for i := 1; i < len(paths); i++ {
				b, e := os.ReadFile(paths[i])
				must(e)
				if !bytes.Equal(b, next[i]) {
					t.Fatal("partial rollback")
				}
			}
		})
	}
}
