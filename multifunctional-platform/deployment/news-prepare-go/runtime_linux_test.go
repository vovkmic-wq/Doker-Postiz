package prepare

import (
	"context"
	"errors"
	"os"
	"syscall"
	"testing"
)

func TestPinnedMount(t *testing.T) {
	good := "11 4 8:32 /admission /run/storage ro,noatime - ext4 /dev/x rw"
	check := func(s string) bool { return matchMount(s, "/run/storage", "8:32", "/admission") }
	if !check(good) || check(good+"\n"+good) || check("11 4 8:32 /admission /run/storage rw - ext4 /dev/x ro") || check("11 4 8:31 /admission /run/storage ro - ext4 /dev/x rw") {
		t.Fatal("mount binding")
	}
}
func TestReadyGeneration(t *testing.T) {
	dir := t.TempDir()
	var st syscall.Stat_t
	if e := syscall.Stat(dir, &st); e != nil {
		t.Fatal(e)
	}
	a := Authority{Directory: dir, Device: st.Dev, Inode: st.Ino}
	ctx := context.Background()
	for _, s := range []string{`{"generation":1}`, `{"generation":2}`} {
		if e := os.WriteFile(dir+"/snapshot.ready.json", []byte(s), 0600); e != nil {
			t.Fatal(e)
		}
		if got, e := a.ActiveReady(ctx); e != nil || got != sha([]byte(s)) {
			t.Fatal(got, e)
		}
	}
	a.Inode++
	if _, e := a.ActiveReady(ctx); !errors.Is(e, ErrAdmission) {
		t.Fatal(e)
	}
}
