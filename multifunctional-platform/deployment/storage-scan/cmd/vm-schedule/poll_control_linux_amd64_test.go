package main

import (
	"encoding/hex"
	"syscall"
	"testing"
)

func TestPollProbe(t *testing.T) {
	for _, pin := range []string{pollDigest, pollNetwork} {
		if b, err := hex.DecodeString(pin); err != nil || len(b) != 32 {
			t.Fatal("invalid control pin")
		}
	}
	raw := []byte(`{"hold":{"polling_rev":165}}`)
	for _, line := range []string{"POLLING 165 66 0\n", "POLLING 165 66 1\n"} {
		if rev, e := probeRevision(raw, 66, line); e != nil || rev != 165 {
			t.Fatal(line)
		}
	}
	for _, line := range []string{"POLLING 166 66 1\n", "POLLING 165 65 1\n", "POLLING 165 66 67\n", "POLLING 165 66 -1\n", "POLLING 165 66 1\nextra", "PAUSED 165\n", "POLLING 165 66 0"} {
		if _, e := probeRevision(raw, 66, line); e == nil {
			t.Fatal(line)
		}
	}
}
func TestControlMount(t *testing.T) {
	s := syscall.Stat_t{Mode: syscall.S_IFREG | 0600, Uid: 10001, Gid: 10001, Size: 40, Nlink: 1}
	if !validControlFile(s) {
		t.Fatal("valid mount refused")
	}
	for i := 0; i < 6; i++ {
		v := s
		switch i {
		case 0:
			v.Mode |= 0040
		case 1:
			v.Mode = syscall.S_IFLNK | 0600
		case 2:
			v.Uid = 0
		case 3:
			v.Gid = 0
		case 4:
			v.Nlink = 2
		case 5:
			v.Size = 0
		}
		if validControlFile(v) {
			t.Fatal(i)
		}
	}
}
