package renewal

import (
	"os"
	"path/filepath"
	"testing"
)

func TestCommitInputs(t *testing.T) {
	for _, mode := range []string{"resume", "conflict", "premature", "link", "unknown", "open"} {
		t.Run(mode, func(t *testing.T) {
			dir := t.TempDir()
			names := []string{"a.json", "b.json", "authority-job.json"}
			files := map[string][]byte{"a.json": []byte("a"), "b.json": []byte("b"), "authority-job.json": []byte("job")}
			a := filepath.Join(dir, names[0])
			if err := os.WriteFile(a, files[names[0]], 0600); err != nil {
				t.Fatal(err)
			}
			var err error
			switch mode {
			case "conflict":
				err = os.WriteFile(a, []byte("x"), 0600)
			case "premature":
				err = os.WriteFile(filepath.Join(dir, names[2]), files[names[2]], 0600)
			case "unknown":
				err = os.WriteFile(filepath.Join(dir, "other"), []byte("x"), 0600)
			case "link":
				err = os.Symlink(a, filepath.Join(dir, names[1]))
			case "open":
				err = os.Chmod(a, 0644)
			}
			if err != nil {
				t.Fatal(err)
			}
			err = commitInputs(dir, names, files)
			if mode == "resume" {
				if err != nil || commitInputs(dir, names, files) != nil {
					t.Fatal("resume", err)
				}
			} else if err == nil {
				t.Fatal("invalid input accepted")
			}
		})
	}
}
