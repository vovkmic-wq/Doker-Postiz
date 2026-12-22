package renewal

import "encoding/json"

func (v VMInput) CheckRecordedCapture() error {
	return CheckCapturePlan(v.Pending, v.Package, number(decode(v.Pending)["activation_revision"]), digest(v.Policy))
}

// CheckCapturePlan binds a dry-run to the barrier revision and independently
// selected live policy. It never authorizes or performs a capture by itself.
func CheckCapturePlan(pending, pkg []byte, revision int64, policyHash string) error {
	evidence, p := decode(pending), decode(pkg)
	cp, _ := evidence["checkpoint"].(string)
	a, d := object(p["capture"]), object(p["dry"])
	b, h, s := object(a["binding"]), object(d["hold"]), object(d["storage"])
	plan := object(a["plan"])
	hash := digest(canonical(plan))
	const commit = "fcfff9d441210642de4db0cf485ba1c35819b21f"
	if revision < 1 || !shaPattern.MatchString(policyHash) || !checkpointName.MatchString(cp) ||
		evidence["package_sha256"] != digest(pkg) || evidence["capture_performed"] != false ||
		number(evidence["activation_revision"]) != revision || p["checkpoint"] != cp || b["checkpoint"] != cp ||
		p["restore_commit"] != commit || a["source_commit"] != commit || b["source_commit"] != commit ||
		number(b["vmid"]) != 113 || b["node"] != "pve" || a["mode"] != "capture" || a["second"] != true ||
		a["expected_live_policy_sha256"] != policyHash || number(a["paused_activation_revision"]) != revision ||
		len(plan) == 0 || evidence["plan_sha256"] != hash || a["independent_plan_sha256"] != hash ||
		b["plan_sha256"] != hash || d["plan_sha"] != hash || d["mode"] != "dry" || d["capture_performed"] != false ||
		number(d["writers"]) != 7 || number(d["components"]) != 14 || h["polling_state"] != "paused" ||
		number(h["polling_rev"]) != revision || h["global_paused"] != true || number(h["paused_targets"]) != 2 ||
		s["maintenance_only"] != true || number(s["policy_revision"]) != 14 || s["reason_code"] != "VERIFIED_BACKUP_ONLY" {
		return invalidInputs
	}
	for _, k := range []string{"active_sources", "inflight_poll", "active_claims", "ready_candidates", "mutation_leases", "open_dispatch"} {
		if h[k] != json.Number("0") {
			return invalidInputs
		}
	}
	return nil
}
