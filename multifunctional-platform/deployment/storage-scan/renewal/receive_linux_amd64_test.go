package renewal

import (
	"bytes"
	"encoding/base64"
	"strings"
	"testing"
)

func TestBadPredecessorType(t *testing.T) {
	prev := strings.Repeat("a", 64)
	cp := "news-vm113-111111111111"
	f := map[string][]byte{
		"cycle-pins": canonical(document{"instance_id": instance, "profile": "news", "schema": "storage-cycle-pins-v3", "sequence": 21, "renewal_sequence": 9, "previous_manifest_sha256": document{}}),
		"context":    canonical(document{"schema": "news-storage-delegation-context-v1", "previous_pins_sequence": 20, "previous_renewal_sequence": 8, "previous_renewal_sha256": prev, "previous_manifest_sha256": document{}}),
		"renewal":    canonical(document{"schema": "news-storage-renewal-v1", "sequence": 9, "previous_sha256": prev}),
	}
	if stageBound(f, cp, 20, prev) {
		t.Fatal("invalid predecessor")
	}
}
func TestReceiveEnvelope(t *testing.T) {
	d := document{}
	for _, name := range stageNames {
		d[name] = base64.StdEncoding.EncodeToString(canonical(document{"name": name}))
	}
	raw := canonical(d)
	files, err := decodeStage(raw)
	if err != nil || !MatchesCurrent(raw, files) {
		t.Fatal("duplicate not recognized")
	}
	delete(files, "context")
	if MatchesCurrent(raw, files) {
		t.Fatal("incomplete set")
	}
	if f, e := decodeStage(raw); e != nil || len(f) != 9 {
		t.Fatal(e)
	}
	for _, bad := range [][]byte{append(raw, 'x'), append([]byte(`{"plan":"e30=",`), raw[1:]...), bytes.Repeat([]byte(" "), 65537)} {
		if _, e := decodeStage(bad); e == nil {
			t.Fatal("bad envelope")
		}
	}
	for _, bad := range []any{nil, "", "e30=\n", "e30", "W10=", base64.StdEncoding.EncodeToString(bytes.Repeat([]byte("a"), 32769))} {
		d["plan"] = bad
		if _, e := decodeStage(canonical(d)); e == nil {
			t.Fatal("bad file")
		}
	}
}
