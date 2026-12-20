package main

import (
	"bytes"
	"os"
	"path/filepath"
	"syscall"
	"testing"
)

func TestSwitchMapping(t *testing.T) {
	old := make([][]byte, 12)
	old[7] = []byte(`{"checkpoint_id":"news-vm113-111111111111"}`)
	line := "STORAGE_ISSUER_ARCHIVE=" + archive + "/observer-news-vm113-111111111111"
	old[10] = []byte("X=1\r\n" + line + "\r\nY=2")
	files := map[string][]byte{}
	for k := range currentPaths {
		files[k] = []byte(k)
	}
	files["backup"] = []byte(`{"checkpoint_id":"news-vm113-222222222222"}`)
	next, cp, e := nextInputs(old, files)
	if e != nil || cp != "news-vm113-222222222222" || len(next) != 12 || !bytes.Equal(next[10], bytes.Replace(old[10], []byte("111111111111"), []byte("222222222222"), 1)) {
		t.Fatal(e)
	}
	for i, k := range []string{"backup", "restore", "boundary", "owner-source", "owner-restored", "plan", "context", "backup", "restore", "renewal", "", "cycle-pins"} {
		if k != "" && !bytes.Equal(next[i], files[k]) {
			t.Fatal(i)
		}
	}
	for _, invalid := range []string{"", line + "\n" + line, "#" + line, line + "x"} {
		old[10] = []byte(invalid)
		if _, _, e := nextInputs(old, files); e == nil {
			t.Fatal("invalid environment")
		}
	}
}
func TestSwitchContended(t *testing.T) {
	dir := t.TempDir()
	for _, n := range []string{".observation-cycle.lock", ".snapshot.lock"} {
		if e := os.WriteFile(filepath.Join(dir, n), nil, 0600); e != nil {
			t.Fatal(e)
		}
	}
	n := 0
	f := func() error { n++; return nil }
	for _, name := range []string{".observation-cycle.lock", ".snapshot.lock"} {
		h, e := os.Open(filepath.Join(dir, name))
		if e != nil {
			t.Fatal(e)
		}
		if e = syscall.Flock(int(h.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); e != nil {
			t.Fatal(e)
		}
		if withSwitchLocks(dir, f) == nil || n != 0 {
			t.Fatal("concurrent writer")
		}
		h.Close()
	}
	if withSwitchLocks(dir, f) != nil || n != 1 {
		t.Fatal("lock leaked")
	}
}
