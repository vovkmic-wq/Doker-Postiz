package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMonitor(t *testing.T) {
	base := t.TempDir()
	root, e := os.OpenRoot(base)
	if e != nil {
		t.Fatal(e)
	}
	defer root.Close()
	prior := sum([]byte("prev"))
	if v, e := restored(root, prior, 20); v || e != nil {
		t.Fatal(v, e)
	}
	p := filepath.Join(base, "job-"+prior)
	if e := os.MkdirAll(filepath.Join(p, "inputs"), 0700); e != nil {
		t.Fatal(e)
	}
	write := func(n string, b []byte) {
		if e := os.WriteFile(filepath.Join(p, n), b, 0600); e != nil {
			t.Fatal(e)
		}
	}
	b := []byte(`{"checkpoint_id":"sample"}`)
	for _, n := range []string{"backup", "restore"} {
		write("inputs/"+n+".json", b)
	}
	raw, _ := json.Marshal(map[string]any{"backup": sum(b), "restore": sum(b), "checkpoint": "sample", "state": "verified", "previous": prior, "sequence": 20, "components": 14})
	write("archive-verified.json", raw)
	if v, e := restored(root, prior, 20); !v || e != nil {
		t.Fatal(v, e)
	}
	if v, e := restored(root, prior, 21); v || e == nil {
		t.Fatal(v, e)
	}
	write("inputs/restore.json", []byte("bad"))
	if v, e := restored(root, prior, 20); v || e == nil {
		t.Fatal(v, e)
	}
	path := filepath.Join(base, "status")
	d := decision{Sequence: 20}
	d.Diagnostic.Code = "CAPTURE_LATE"
	if e := report(path, d, nil); e != nil {
		t.Fatal(e)
	}
	old, _ := os.Stat(path)
	if e := report(path, d, nil); e != nil {
		t.Fatal(e)
	}
	next, _ := os.Stat(path)
	if !os.SameFile(old, next) {
		t.Fatal("duplicate")
	}
	for _, code := range []string{"TRANSFER_LATE", "OK"} {
		d.Diagnostic.Code = code
		if e := report(path, d, nil); e != nil {
			t.Fatal(e)
		}
		got, _ := os.ReadFile(path)
		if !strings.Contains(string(got), code) {
			t.Fatal(code)
		}
	}
}
