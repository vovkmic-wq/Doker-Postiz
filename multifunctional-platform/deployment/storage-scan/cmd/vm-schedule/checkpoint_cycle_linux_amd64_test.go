package main

import (
	"os"
	"strings"
	"testing"
)

func TestPendingPlan(t *testing.T) {
	h := strings.Repeat("a", 64)
	raw := `{"activation_revision":166,"capture_performed":false,"checkpoint":"news-vm113-123456789abc","package_sha256":"` + h + `","plan_sha256":"` + h + `"}`
	_, b, e := pendingPlan([]byte(raw), 166)
	if e != nil || string(b) != raw {
		t.Fatal(e)
	}
	for _, x := range []string{strings.Replace(raw, "166", "167", 1), strings.Replace(raw, "false", "{}", 1), raw[:len(raw)-1] + `,"hold":{}}`, strings.Replace(raw, "166", "166.0", 1)} {
		if _, _, e := pendingPlan([]byte(x), 166); e == nil {
			t.Fatal("invalid plan accepted")
		}
	}
}
func TestArmCapture(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("requires VM file ownership")
	}
	base, e := os.MkdirTemp("/tmp", "arm-")
	if e != nil {
		t.Fatal(e)
	}
	defer os.RemoveAll(base)
	cp := "news-vm113-123456789abc"
	if e = os.Mkdir(base+"/"+cp, 0700); e != nil {
		t.Fatal(e)
	}
	d, e := switchDir(base+"/"+cp, true)
	if e != nil {
		t.Fatal(e)
	}
	defer d.Close()
	id := strings.Repeat("a", 64)
	data := []byte(`{"checkpoint":"` + cp + `"}`)
	calls := 0
	if armCapture(base, id, d, cp, data, func() bool { calls++; return calls == 1 }) == nil || !switchAbsent(base+"/job-"+id) {
		t.Fatal("preflight consumed job")
	}
	alive := func() bool { return true }
	if e = armCapture(base, id, d, cp, data, alive); e != nil {
		t.Fatal(e)
	}
	if armCapture(base, id, d, cp, data, alive) == nil {
		t.Fatal("duplicate capture")
	}
	if retirePartial(base, id, cp, append(data, ' ')) == nil {
		t.Fatal("different intent")
	}
	if e = retirePartial(base, id, cp, data); e != nil || !switchAbsent(base+"/job-"+id) {
		t.Fatal(e)
	}
	if got, e := os.ReadFile(base + "/aborted-" + id + "-" + cp + "/pending.json"); e != nil || string(got) != string(data) {
		t.Fatal("lost intent", e)
	}
	if retirePartial(base, id, cp, data) == nil {
		t.Fatal("retired twice")
	}
}

func TestCheckpointRoster(t *testing.T) {
	const raw = `{"mode":"dry","components":14,"writers":7,"capture_performed":false,"storage":{"maintenance_only":true,"policy_revision":14,"reason_code":"VERIFIED_BACKUP_ONLY"},"hold":{"polling_rev":165,"active_sources":66,"polling_state":"polling","paused_targets":2,"active_claims":0,"ready_candidates":0,"open_dispatch":0,"mutation_leases":0}}`
	if n, e := checkpointRoster([]byte(raw)); e != nil || n != 66 {
		t.Fatal(n, e)
	}
	for _, p := range [][2]string{{"66", "0"}, {"165", "-1"}, {"false", "true"}, {"VERIFIED_BACKUP_ONLY", "UNKNOWN"}, {"polling\"", "paused\""}, {"\"active_claims\":0", "\"active_claims\":1"}, {"\"active_sources\":66", "\"active_sources\":1,\"active_sources\":66"}} {
		if _, e := checkpointRoster([]byte(strings.Replace(raw, p[0], p[1], 1))); e == nil {
			t.Fatal(p)
		}
	}
}
