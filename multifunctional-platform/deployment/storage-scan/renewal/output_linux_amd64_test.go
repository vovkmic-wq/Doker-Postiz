package renewal

import (
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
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

func TestCommitInputsCrash(t *testing.T) {
	names := []string{"a.json", "authority-job.json"}
	files := map[string][]byte{"a.json": []byte("a"), "authority-job.json": []byte("job")}
	if os.Getenv("NEWS_TEST_ANON_CRASH") == "1" && len(os.Args) > 1 && os.Args[len(os.Args)-1] == "crash-child" {
		d, e := os.Open(".")
		if e != nil {
			t.Fatal(e)
		}
		defer d.Close()
		if e = linkInput(int(d.Fd()), names[0], files[names[0]]); e != nil {
			t.Fatal(e)
		}
		f, e := stageInput(int(d.Fd()), files[names[1]])
		if e != nil {
			t.Fatal(e)
		}
		defer f.Close()
		if e = syscall.Kill(os.Getpid(), syscall.SIGKILL); e != nil {
			t.Fatal(e)
		}
		t.Fatal("SIGKILL failed")
	}
	dir := t.TempDir()
	exe, e := os.Executable()
	if e != nil {
		t.Fatal(e)
	}
	cmd := exec.Command(exe, "-test.run=^TestCommitInputsCrash$", "crash-child")
	cmd.Dir = dir
	cmd.Env = append(os.Environ(), "NEWS_TEST_ANON_CRASH=1")
	out, err := cmd.CombinedOutput()
	exit, ok := err.(*exec.ExitError)
	if !ok || exit.Sys().(syscall.WaitStatus).Signal() != syscall.SIGKILL {
		t.Fatalf("child: %v %s", err, out)
	}
	entries, e := os.ReadDir(dir)
	if e != nil || len(entries) != 1 || entries[0].Name() != names[0] {
		t.Fatal("unexpected crash residue", entries, e)
	}
	if e = commitInputs(dir, names, files); e != nil {
		t.Fatal(e)
	}
	for _, name := range names {
		got, e := os.ReadFile(filepath.Join(dir, name))
		if e != nil || string(got) != string(files[name]) {
			t.Fatal("recovery", name, e)
		}
	}
	unknown := filepath.Join(dir, ".incoming-legacy")
	if e = os.WriteFile(unknown, []byte("preserve"), 0600); e != nil {
		t.Fatal(e)
	}
	if commitInputs(dir, names, files) == nil {
		t.Fatal("unknown residue accepted")
	}
	if got, e := os.ReadFile(unknown); e != nil || string(got) != "preserve" {
		t.Fatal("unknown residue changed", e)
	}
}
