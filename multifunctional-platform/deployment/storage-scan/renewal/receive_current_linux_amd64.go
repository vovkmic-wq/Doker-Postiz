package renewal

import (
	"bytes"
	"crypto/ed25519"
	"time"
)

// ValidateCurrent authenticates the installed generation for recovery only.
// Expiry prevents admission but does not erase the last trusted chain head.
func (v Receiver) ValidateCurrent(f map[string][]byte, now time.Time) error {
	if len(f) != len(stageNames) {
		return badStage
	}
	for _, k := range stageNames {
		if decode(f[k]) == nil {
			return badStage
		}
	}
	for k, raw := range map[string][]byte{"cycle-pins": v.Previous.Manifest, "renewal": v.Previous.Renewal, "backup": v.Previous.Backup, "restore": v.Previous.Restore, "plan": v.PriorPlan} {
		if !bytes.Equal(raw, f[k]) {
			return badStage
		}
	}
	keys := map[string]bool{}
	for _, k := range []ed25519.PublicKey{v.Trust.Owner, v.Trust.Verifier, v.Boundary, v.Generation} {
		if len(k) != ed25519.PublicKeySize || keys[string(k)] {
			return badStage
		}
		keys[string(k)] = true
	}
	w, err := Inspect(v.Previous, v.Trust, now)
	if err != nil {
		return err
	}
	prep := Preparation{Previous: v.Previous, Generation: v.Generation}
	if e := prep.CheckPlan(f["plan"]); e != nil {
		return e
	}
	p, r, c := decode(f["cycle-pins"]), decode(f["renewal"]), decode(f["context"])
	pins := object(p["pins"])
	prior, _ := r["previous_sha256"].(string)
	a := decode(f["backup"])
	cp, _ := a["checkpoint_id"].(string)
	m := object(decode(v.Previous.Policy)["mandate"])
	rules := object(m["rules"])
	ttl := number(m["interval_seconds"])
	if _, ok := m["delegation_ttl_seconds"]; ok {
		ttl = number(m["delegation_ttl_seconds"])
	}
	issued, expires := stamp(p["issued_at"]), stamp(p["expires_at"])
	if len(p) != 15 || len(r) != 7 || len(c) != 6 || len(pins) != 7 || len(object(c["fixed_pins"])) != 5 ||
		number(c["previous_renewal_sequence"]) < 1 || !stageBound(f, cp, v.Trust.Sequence-1, prior) ||
		issued.After(now) || expires.After(w.Deadline) || ttl < number(m["interval_seconds"]) || ttl > min(number(rules["backup_max_age_seconds"]), number(rules["restore_max_age_seconds"])) || expires.After(issued.Add(time.Duration(ttl)*time.Second)) ||
		p["policy_key_id"] != "vm113-news-ru-storage-policy" || !validPin.MatchString(srcDigest(rules["observer_image_digest"])) || p["image_digest"] != rules["observer_image_digest"] || rules["publication_authority"] != false {
		return badStage
	}
	for _, k := range []string{"tables", "readiness"} {
		h, _ := pins[k].(string)
		if !validPin.MatchString(h) {
			return badStage
		}
	}
	plan := decode(f["plan"])
	auth := object(plan["owner_generation"])
	edge := decode(f["boundary"])
	if len(edge) != 14 || edge["schema"] != "storage-checkpoint-boundary-v1" || !signed(edge, v.Boundary, "checkpoint-boundary") || edge["instance_id"] != instance || edge["profile"] != "news" || edge["fence_id"] != "fence-"+cp {
		return badStage
	}
	writers := captureIDs(list(plan["expected_writers"]), 256)
	ids := captureIDs(list(plan["required_components"]), 64)
	rows := list(edge["captures"])
	if writers == nil || ids == nil || !bytes.Equal(canonical(writers), canonical(edge["writers"])) || len(rows) != len(ids) {
		return badStage
	}
	var last time.Time
	for i, id := range ids {
		row := object(rows[i])
		start, end := stamp(row["started_at"]), stamp(row["finished_at"])
		if len(row) != 3 || row["component_id"] != id || start.IsZero() || start.Before(last) || end.Before(start) || i == 0 && start != stamp(edge["opened_at"]) {
			return badStage
		}
		last = end
	}
	if last != stamp(edge["closed_at"]) || last.After(stamp(a["verified_at"])) {
		return badStage
	}
	floor := number(auth["sequence_floor"])
	if floor < 1 || floor >= 1<<62 {
		return badStage
	}
	for i, role := range []string{"source", "restored"} {
		d := decode(f["owner-"+role])
		if len(d) != 13 || !signed(d, v.Generation, "vm113-owner-generation-v1") || d["schema"] != "storage-owner-generation-receipt-v1" || d["instance_id"] != instance || d["profile"] != "news" || d["role"] != role || d["checkpoint_id"] != cp || d["fence_id"] != "fence-"+cp || number(d["sequence"]) != floor+int64(i) {
			return badStage
		}
		for field, pin := range map[string]string{"owner_lock_sha256": "owner_lock_sha256", "deployment_sha256": "deployment_sha256", "runtime_sha256": role + "_runtime_sha256"} {
			h, _ := auth[pin].(string)
			if !validPin.MatchString(h) || d[field] != h {
				return badStage
			}
		}
		for k, target := range map[string]string{"source_receipt_sha256": "owner-source", "restore_receipt_sha256": "restore"} {
			got, ok := d[k]
			if !ok || i == 0 && got != nil || i == 1 && got != digest(f[target]) {
				return badStage
			}
		}
	}
	return nil
}
