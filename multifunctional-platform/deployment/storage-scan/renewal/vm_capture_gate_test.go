package renewal

import "testing"

func TestCaptureGate(t *testing.T) {
	const commit = "fcfff9d441210642de4db0cf485ba1c35819b21f"
	const cp = "news-vm113-123456789abc"
	plan := document{"profile": "news"}
	hash := digest(canonical(plan))
	policy := digest([]byte("policy"))
	hold := document{"active_sources": 0, "inflight_poll": 0, "active_claims": 0, "ready_candidates": 0, "mutation_leases": 0, "open_dispatch": 0, "global_paused": true, "paused_targets": 2, "polling_state": "paused", "polling_rev": 164}
	storage := document{"maintenance_only": true, "policy_revision": 14, "reason_code": "VERIFIED_BACKUP_ONLY"}
	dry := document{"mode": "dry", "hold": hold, "storage": storage, "components": 14, "writers": 7, "plan_sha": hash, "capture_performed": false}
	binding := document{"source_commit": commit, "vmid": 113, "node": "pve", "checkpoint": cp, "plan_sha256": hash}
	capture := document{"binding": binding, "source_commit": commit, "plan": plan, "mode": "capture", "second": true, "expected_live_policy_sha256": policy, "paused_activation_revision": 164, "independent_plan_sha256": hash}
	p := document{"checkpoint": cp, "capture": capture, "dry": dry, "restore_commit": commit}
	check := func(n int64, ph string) error {
		raw := canonical(p)
		ev := canonical(document{"checkpoint": cp, "package_sha256": digest(raw), "activation_revision": 164, "plan_sha256": hash, "capture_performed": false})
		return CheckCapturePlan(ev, raw, n, ph)
	}
	if e := check(164, policy); e != nil {
		t.Fatal(e)
	}
	if check(165, policy) == nil || check(164, digest(nil)) == nil {
		t.Fatal("unbound activation or policy")
	}
	for _, tc := range []struct {
		d document
		k string
		v any
	}{
		{binding, "vmid", 112}, {binding, "checkpoint", "news-vm113-123456789abd"}, {plan, "profile", "other"},
		{hold, "inflight_poll", nil}, {hold, "ready_candidates", false}, {hold, "mutation_leases", 1}, {hold, "global_paused", false},
		{hold, "active_claims", "0"}, {hold, "polling_rev", 163}, {storage, "maintenance_only", false}, {dry, "capture_performed", true}, {capture, "second", false},
	} {
		original := tc.d[tc.k]
		tc.d[tc.k] = tc.v
		if check(164, policy) == nil {
			t.Error(tc.k)
		}
		tc.d[tc.k] = original
	}
}
