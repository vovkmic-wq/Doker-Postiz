package renewal

import (
	"bytes"
	"os"
	"path/filepath"
	"testing"
)

func TestStoreReceived(t *testing.T) {
	for _, mode := range []string{"restart", "wrong_bytes", "missing", "extra", "dir_link", "file_link", "hardlink", "public", "partial_input", "unknown_input", "replaced_dir", "broken_link"} {
		t.Run(mode, func(t *testing.T) {
			root := t.TempDir()
			path := filepath.Join(root, receivedName)
			first := filepath.Join(path, "backup.json")
			files := map[string][]byte{}
			for _, k := range stageNames {
				files[k] = canonical(document{"name": k})
			}
			must := func(e error) {
				if e != nil {
					t.Fatal(e)
				}
			}
			open := func() *os.File { d, e := os.Open(root); must(e); return d }
			job := open()
			defer job.Close()
			if mode == "partial_input" || mode == "unknown_input" {
				if mode == "partial_input" {
					delete(files, "backup")
				} else {
					files["x"] = []byte("x")
				}
				if StoreReceived(job, files) == nil {
					t.Fatal("invalid input")
				}
				if _, e := os.Lstat(path); !os.IsNotExist(e) {
					t.Fatal(e)
				}
				return
			}
			partial := filepath.Join(root, ".receive-abandoned")
			must(os.Mkdir(partial, 0700))
			must(os.WriteFile(filepath.Join(partial, "backup.json"), []byte("old"), 0600))
			must(StoreReceived(job, files))
			old, e := os.Stat(first)
			must(e)
			switch mode {
			case "wrong_bytes":
				files["backup"] = []byte("new")
			case "missing":
				must(os.Remove(first))
			case "extra":
				must(os.WriteFile(filepath.Join(path, "unexpected"), []byte("extra"), 0600))
			case "dir_link":
				must(os.Rename(path, path+"-old"))
				must(os.Symlink(path+"-old", path))
			case "broken_link":
				must(os.Rename(path, path+"-old"))
				must(os.Symlink(path+"-missing", path))
			case "file_link":
				must(os.Rename(first, root+"/copy"))
				must(os.Symlink(root+"/copy", first))
			case "hardlink":
				must(os.Link(first, root+"/second"))
			case "public":
				must(os.Chmod(first, 0644))
			case "replaced_dir":
				handle, e := receivedDir(int(job.Fd()), receivedName)
				must(e)
				defer handle.Close()
				must(os.Rename(path, path+"-old"))
				must(os.Mkdir(path, 0700))
				if checkReceived(int(job.Fd()), receivedName, handle, files) == nil {
					t.Fatal("replacement accepted")
				}
			}
			again := open()
			defer again.Close()
			err := StoreReceived(again, files)
			if mode == "restart" {
				must(err)
				current, e := os.Stat(first)
				must(e)
				if !os.SameFile(old, current) {
					t.Fatal("rewritten")
				}
			} else if err == nil {
				t.Fatal("invalid replay accepted")
			}
			b, e := os.ReadFile(filepath.Join(partial, "backup.json"))
			must(e)
			if !bytes.Equal(b, []byte("old")) {
				t.Fatal("orphan was changed")
			}
		})
	}
}
