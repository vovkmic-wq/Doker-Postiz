package renewal

import (
	"bytes"
	"encoding/base64"
	"fmt"
	"os"
	"path/filepath"
	"testing"
)

// Explicit local-only replay of a previously transferred checkpoint.
// Only the test's private directory receives output. No bridge or signing keys.
func TestReplayArchive(t *testing.T) {
	src := os.Getenv("NEWS_TEST_VERIFIED_ARCHIVE")
	if src == "" {
		t.Skip("requires a retained OMV checkpoint")
	}
	read := func(name string) []byte {
		b, e := os.ReadFile(filepath.Join(src, name))
		if e != nil {
			t.Fatal(e)
		}
		return b
	}
	receipt := read("transfer.json")
	prev, err := bridge(receipt)
	if err != nil {
		t.Fatal(err)
	}
	dir, err := os.Open(src)
	if err != nil {
		t.Fatal(err)
	}
	defer dir.Close()
	stage, err := LoadStage(dir, filepath.Base(src), number(prev["sequence"]), prev["previous"].(string))
	if err != nil {
		t.Fatal(err)
	}
	t.Log("verified local staging envelope", stage.Sequence, len(stage.payload))
	if _, err := decodeStage(stage.payload); err != nil {
		t.Fatal(err)
	}
	files := document{}
	for _, name := range required {
		files[name] = base64.StdEncoding.EncodeToString(read("documents/" + name + ".json"))
	}
	first := canonical(document{"state": "ready", "sequence": prev["sequence"], "previous": prev["previous"], "sha256": prev["sha256"], "documents": files})
	rows := list(decode(read("documents/backup.json"))["components"])
	root := filepath.Join(t.TempDir(), "copy")
	chunks := 0
	get := func(op string) ([]byte, error) {
		if op == "next-docs" {
			return first, nil
		}
		var seq, off int64
		var i int
		if n, e := fmt.Sscanf(op, "part:%d:%d:%d", &seq, &i, &off); e != nil || n != 3 || seq != number(prev["sequence"]) {
			t.Fatal(op)
		}
		row := object(rows[i])
		name := row["artifact"].(string)
		if !artifactName.MatchString(name) {
			t.Fatal("invalid name")
		}
		f, e := os.Open(filepath.Join(src, "archive", name))
		if e != nil {
			t.Fatal(e)
		}
		defer f.Close()
		raw := make([]byte, min(524288, number(row["byte_length"])-off))
		if _, e = f.ReadAt(raw, off); e != nil {
			t.Fatal(e)
		}
		chunks++
		return canonical(packet(row["sha256"].(string), off, raw)), nil
	}
	run := func() {
		s, e := Import(root, object(prev["sha256"])["policy"].(string), get, func(n int64) bool { return n > 0 && n <= 1<<30 })
		if e != nil {
			t.Fatal(e)
		}
		t.Log(s, chunks)
	}
	run()
	firstCount := chunks
	got, e := os.ReadFile(filepath.Join(root, filepath.Base(src), "transfer.json"))
	if e != nil || !bytes.Equal(got, receipt) {
		t.Fatal("receipt differs")
	}
	run()
	if chunks != firstCount {
		t.Fatal("repeated reads")
	}
	if prior := os.Getenv("NEWS_TEST_PREVIOUS_MANIFEST"); prior != "" {
		final := filepath.Join(root, filepath.Base(src), "final")
		if err := os.Mkdir(final, 0700); err != nil {
			t.Fatal(err)
		}
		for _, k := range stageNames {
			if err := os.WriteFile(filepath.Join(final, k+".json"), read("final/"+k+".json"), 0600); err != nil {
				t.Fatal(err)
			}
		}
		old, err := os.ReadFile(prior)
		if err != nil {
			t.Fatal(err)
		}
		fetch := func(op string) ([]byte, error) {
			if op == "evidence" {
				return canonical(document{"cycle-pins": base64.StdEncoding.EncodeToString(old)}), nil
			}
			return get(op)
		}
		calls := 0
		send := func(b []byte) ([]byte, error) {
			calls++
			if !bytes.Equal(b, stage.payload) {
				t.Fatal("wire mismatch")
			}
			return canonical(document{"state": "staged", "digest": stage.digest}), nil
		}
		for range 2 {
			status, err := StageNext(root, object(prev["sha256"])["policy"].(string), fetch, send, stamp(decode(read("final/cycle-pins.json"))["issued_at"]))
			if err != nil || calls != 1 {
				t.Fatal(err, calls)
			}
			t.Log(status)
		}
	}
}
