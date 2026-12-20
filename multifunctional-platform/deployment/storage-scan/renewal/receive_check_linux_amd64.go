package renewal

import (
	"bytes"
	"crypto/ed25519"
	"time"
)

// Receiver uses local trusted state and the independently verified archive.
// Check does not write files or grant admission.
type Receiver struct {
	Previous             Bundle
	Trust                Trust
	PriorPlan            []byte
	Generation, Boundary ed25519.PublicKey
	Backup, Restore      []byte
}

func (v Receiver) Check(raw []byte, now time.Time) (map[string][]byte, error) {
	if _, e := Inspect(v.Previous, v.Trust, now); e != nil {
		return nil, e
	}
	prep := Preparation{Previous: v.Previous, Generation: v.Generation}
	if e := prep.CheckPlan(v.PriorPlan); e != nil {
		return nil, e
	}
	f, e := decodeStage(raw)
	if e != nil {
		return nil, e
	}
	old := decode(v.Previous.Manifest)
	pins := object(old["pins"])
	cp, _ := decode(v.Backup)["checkpoint_id"].(string)
	previous := digest(v.Previous.Renewal)
	if !bytes.Equal(f["backup"], v.Backup) || !bytes.Equal(f["restore"], v.Restore) || !stageBound(f, cp, v.Trust.Sequence, previous) {
		return nil, badStage
	}
	ctx := decode(f["context"])
	if len(ctx) != 6 || len(object(ctx["fixed_pins"])) != 5 || ctx["previous_manifest_sha256"] != v.Trust.ManifestHash || number(ctx["previous_renewal_sequence"]) != number(old["renewal_sequence"]) {
		return nil, badStage
	}
	edge := decode(f["boundary"])
	if !signed(edge, v.Boundary, "checkpoint-boundary") || edge["instance_id"] != instance || edge["profile"] != "news" || edge["fence_id"] != "fence-"+cp {
		return nil, badStage
	}
	plan := decode(v.PriorPlan)
	auth := object(plan["owner_generation"])
	source := decode(f["owner-source"])
	restored := decode(f["owner-restored"])
	floor := number(source["sequence"])
	if floor <= number(auth["sequence_floor"])+1 || number(restored["sequence"]) != floor+1 || restored["source_receipt_sha256"] != digest(f["owner-source"]) || restored["restore_receipt_sha256"] != digest(v.Restore) {
		return nil, badStage
	}
	for role, d := range map[string]document{"source": source, "restored": restored} {
		if !signed(d, v.Generation, "vm113-owner-generation-v1") || d["role"] != role || d["checkpoint_id"] != cp || d["instance_id"] != instance || d["profile"] != "news" || d["fence_id"] != "fence-"+cp {
			return nil, badStage
		}
		h, _ := d["runtime_sha256"].(string)
		if !validPin.MatchString(h) {
			return nil, badStage
		}
		auth[role+"_runtime_sha256"] = h
	}
	for _, k := range []string{"owner_lock_sha256", "deployment_sha256"} {
		h, _ := source[k].(string)
		if !validPin.MatchString(h) || restored[k] != h {
			return nil, badStage
		}
		auth[k] = h
	}
	auth["sequence_floor"] = floor
	if !bytes.Equal(canonical(plan), f["plan"]) {
		return nil, badStage
	}
	tables, _ := pins["tables"].(string)
	readiness, _ := pins["readiness"].(string)
	project, _ := old["project"].(string)
	kid, _ := old["policy_key_id"].(string)
	tr := Transition{Current: v.Trust, RenewalSequence: number(old["renewal_sequence"]), RenewalHash: previous, Policy: digest(v.Previous.Policy), Tables: tables, Readiness: readiness, Plan: digest(canonical(plan)), Boundary: digest(f["boundary"]), Project: project, PolicyKeyID: kid, LastBackup: stamp(decode(v.Previous.Backup)["verified_at"])}
	_, e = InspectSuccessor(Bundle{f["cycle-pins"], f["renewal"], v.Previous.Policy, v.Backup, v.Restore}, tr, now)
	if e != nil {
		return nil, e
	}
	return f, nil
}
