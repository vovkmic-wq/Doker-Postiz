package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestCheckpointDrain(t *testing.T) {
	for _, tc := range []struct {
		count string
		probe bool
		tries int
		ok    bool
	}{{"0", false, 1, true}, {"1", false, 211, false}, {"1", true, 1, false}, {"bad", false, 1, false}, {"finish", false, 3, true}} {
		tries := 0
		e := drain(func(p string, args ...string) (string, error) {
			tries++
			if p != "/usr/bin/docker" || !strings.Contains(args[len(args)-1], "begin read only;") {
				t.Fatal("unexpected command")
			}
			if tc.count == "finish" {
				if tries == 3 {
					return "0", nil
				}
				return "1", nil
			}
			return tc.count, nil
		}, func(d time.Duration) {
			if d != 4*time.Second {
				t.Fatal(d)
			}
		}, tc.probe)
		if (e == nil) != tc.ok || tries != tc.tries {
			t.Fatal(tc, e, tries)
		}
	}
}
func TestCheckpointDry(t *testing.T) {
	const good = `{"mode":"dry","components":14,"writers":7,"storage":{"maintenance_only":true,"policy_revision":14},"hold":{"polling_state":"polling","paused_targets":2,"active_claims":0,"ready_candidates":0,"open_dispatch":0,"mutation_leases":0}}`
	if !dryClear(good) {
		t.Fatal("rejected dry")
	}
	for _, bad := range []string{"WAITING", good + "{}", strings.Replace(good, "true", "false", 1), strings.Replace(good, "14", "15", 1), strings.Replace(good, "2", "1", 1), strings.Replace(good, "7", "6", 1), strings.Replace(good, "0", "null", 1), strings.Replace(good, "0", "1", 1), strings.Replace(good, "0", "0,\"active_claims\":0", 1)} {
		if dryClear(bad) {
			t.Fatal(bad)
		}
	}
}
func TestCheckpointPending(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("requires root ownership")
	}
	d := filepath.Join(t.TempDir(), "job")
	if ok, e := checkpointPending(d); ok || e != nil {
		t.Fatal(e)
	}
	if e := os.Mkdir(d, 0700); e != nil {
		t.Fatal(e)
	}
	if _, e := checkpointPending(d); e == nil {
		t.Fatal("unfinished job")
	}
	p := filepath.Join(d, "verified.json")
	if e := os.WriteFile(p, []byte("broken"), 0600); e != nil {
		t.Fatal(e)
	}
	if _, e := checkpointPending(d); e == nil {
		t.Fatal("broken receipt")
	}
	if e := os.WriteFile(p, []byte(`{"checkpoint":"id"}`), 0600); e != nil {
		t.Fatal(e)
	}
	if ok, e := checkpointPending(d); !ok || e != nil {
		t.Fatal(e)
	}
}
