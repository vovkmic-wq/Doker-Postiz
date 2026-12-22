package main

import (
	"os"
	"syscall"
	"testing"
)

func TestCheckpointScope(t *testing.T) {
	if os.Geteuid() != 0 || os.Getegid() != 0 {
		t.Skip("root:root fixture required")
	}
	// hashlib.sha256(json.dumps({n: hashlib.sha256(n.encode()).hexdigest() for n in names},sort_keys=True).encode()).hexdigest()
	const want = "b4293987a94c3bc3a354ed1539e13cb829018cb18b882fa1aac7382d8c38443f"
	base := t.TempDir()
	dir := base + "/scripts"
	check := func(e error) {
		t.Helper()
		if e != nil {
			t.Fatal(e)
		}
	}
	reject := func(d string) {
		t.Helper()
		if checkpointScope(d, want) == nil {
			t.Fatal("unexpected acceptance", d)
		}
	}
	check(os.Mkdir(dir, 0700))
	for _, name := range checkpointScopeNames {
		check(os.WriteFile(dir+"/"+name, []byte(name), 0755))
	}
	check(checkpointScope(dir, want))
	if checkpointScope(dir, want+" ") == nil {
		t.Fatal("bad digest")
	}
	reject("scripts")
	check(os.Symlink(base, base+"/linked"))
	reject(base + "/linked/scripts")
	check(os.Chmod(dir, 0755))
	reject(dir)
	check(os.Chmod(dir, 0700))
	check(os.Chown(dir, 65534, 0))
	reject(dir)
	check(os.Chown(dir, 0, 0))
	path := dir + "/baseline.json"
	check(os.Chown(path, 65534, 0))
	reject(dir)
	check(os.Chown(path, 0, 0))
	for _, mode := range []os.FileMode{0620, 0602} {
		check(os.Chmod(path, mode))
		reject(dir)
	}
	check(os.Chmod(path, 0600))
	check(os.Link(path, base+"/hard"))
	reject(dir)
	check(os.Remove(base + "/hard"))
	check(os.Rename(path, base+"/original"))
	reject(dir)
	check(os.Symlink(base+"/original", path))
	reject(dir)
	check(os.Remove(path))
	check(syscall.Mkfifo(path, 0600))
	reject(dir)
	check(os.Remove(path))
	check(os.Rename(base+"/original", path))
	check(checkpointScope(dir, want))
	check(os.WriteFile(path, []byte("tampered"), 0600))
	reject(dir)
}
