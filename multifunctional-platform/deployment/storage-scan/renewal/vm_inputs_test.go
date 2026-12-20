package renewal

import (
	"strings"
	"testing"
)

func TestVMCheckpoint(t *testing.T) {
	id := "news-vm113-111111111111"
	prior := strings.Repeat("a", 64)
	ev := canonical(document{"checkpoint": id})
	report := document{"previous": prior, "sequence": 19, "checkpoint": id, "components": 14, "state": "verified"}
	v := VMInput{Previous: prior, Sequence: 19, Pending: ev, Verified: ev, Report: canonical(report)}
	if cp, e := v.Checkpoint(); e != nil || cp != id {
		t.Fatal(cp, e)
	}
	for k, bad := range (document{"checkpoint": "../", "sequence": 20, "previous": nil, "components": 13, "state": "pending"}) {
		old := report[k]
		report[k] = bad
		v.Report = canonical(report)
		if _, e := v.Checkpoint(); e == nil {
			t.Fatal(k)
		}
		report[k] = old
	}
	v.Report = canonical(report)
	v.Pending = nil
	if _, e := v.Checkpoint(); e == nil {
		t.Fatal("missing pending")
	}
}
