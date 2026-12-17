package main

import (
	"os"
	"syscall"
	"testing"
	"time"
)

func TestLinksAndLimits(t *testing.T) {
	dir := t.TempDir()
	must := func(e error) {
		if e != nil {
			t.Fatal(e)
		}
	}
	must(os.WriteFile(dir+"/data", []byte("payload"), 0600))
	must(os.Link(dir+"/data", dir+"/duplicate"))
	must(os.Symlink("/proc", dir+"/external"))
	fd, e := syscall.Open(dir, pathOnly|syscall.O_DIRECTORY, 0)
	must(e)
	defer syscall.Close(fd)
	fresh := func() *budget { return &budget{32, time.Now().Add(time.Minute)} }
	m, e := scan(fd, fresh(), seen{}, nil)
	must(e)
	var want uint64
	for _, p := range []string{"", "/data", "/external"} {
		var st syscall.Stat_t
		must(syscall.Lstat(dir+p, &st))
		want += uint64(st.Blocks) * 512
	}
	if m.Bytes != want || m.Inodes != 3 || m.Entries != 4 || !m.Complete {
		t.Fatal(m, want)
	}
	for _, b := range []*budget{{1, time.Now().Add(time.Minute)}, {100, time.Now().Add(-time.Second)}} {
		if m, e := scan(fd, b, seen{}, nil); e == nil || m.Complete {
			t.Fatal("budget ignored")
		}
	}
}
func TestNoMountCrossing(t *testing.T) {
	fd, e := syscall.Open("/", pathOnly|syscall.O_DIRECTORY, 0)
	if e != nil {
		t.Fatal(e)
	}
	defer syscall.Close(fd)
	c, e := child(fd, "proc")
	if e == nil {
		syscall.Close(c)
	}
	if e != syscall.EXDEV {
		t.Fatal(e)
	}
}
