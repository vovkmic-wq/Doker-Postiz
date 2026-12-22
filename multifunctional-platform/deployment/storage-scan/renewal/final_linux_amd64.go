package renewal

import (
	"bytes"
	"encoding/base64"
	"os"
)

// FinalMounted replays the two signed boundary documents against the verified
// committed ledger pair. The sole private-key operation is sealing new pins.
// Existing pins must validate at the current clock and are never reissued.
func (p Preparation) FinalMounted(root *os.File, inputs map[string][]byte, transfer, priorPlan []byte, proof AuthorityProof, existing []byte, sign func([]byte) ([]byte, error)) (map[string][]byte, error) {
	if !bytes.Equal(inputs["authority-job"], proof.Job) || !bytes.Equal(p.Generation, proof.OwnerGeneration) || proof.Floor != number(decode(proof.Job)["sequence_floor"])+2 {
		return nil, invalidIssue
	}
	call := 0
	replay := func(body []byte) ([]byte, error) {
		if call >= 2 {
			return nil, invalidIssue
		}
		doc := decode([][]byte{proof.Boundary, proof.Issuance}[call])
		call++
		if !signed(doc, proof.BoundaryKey, "checkpoint-boundary") {
			return nil, invalidIssue
		}
		sig, _ := object(doc["signature"])["value"].(string)
		delete(doc, "signature")
		if !bytes.Equal(body, canonical(doc)) {
			return nil, invalidIssue
		}
		return base64.StdEncoding.Strict().DecodeString(sig)
	}
	checked, e := p.IssueMounted(root, inputs, transfer, digest(proof.Job), proof.BoundaryKey, func([]byte, string) ([]byte, error) { return proof.Pair, nil }, replay)
	if e != nil {
		return nil, e
	}
	if call != 2 || !bytes.Equal(checked.Boundary, proof.Boundary) || !bytes.Equal(checked.Issuance, proof.Issuance) {
		return nil, invalidIssue
	}
	old := decode(p.Previous.Manifest)
	pins := object(old["pins"])
	plan := decode(priorPlan)
	authority := object(plan["owner_generation"])
	if err := p.CheckPlan(priorPlan); err != nil {
		return nil, err
	}
	for _, k := range []string{"owner_lock", "deployment", "source_runtime", "restored_runtime"} {
		authority[k+"_sha256"] = digest(inputs[k])
	}
	authority["sequence_floor"] = proof.Floor - 2
	newPlan := canonical(plan)
	tables, _ := pins["tables"].(string)
	readiness, _ := pins["readiness"].(string)
	project, _ := old["project"].(string)
	policyKey, _ := old["policy_key_id"].(string)
	tr := Transition{Current: p.Trust, RenewalSequence: number(old["renewal_sequence"]), RenewalHash: digest(p.Previous.Renewal), Policy: digest(inputs["policy"]), Tables: tables, Readiness: readiness, Plan: digest(newPlan), Boundary: digest(proof.Boundary), Project: project, PolicyKeyID: policyKey, LastBackup: stamp(decode(p.Previous.Backup)["verified_at"])}
	fixed := document{"policy": tr.Policy, "tables": tables, "readiness": readiness, "plan": tr.Plan, "boundary": tr.Boundary}
	ctx := document{"schema": "news-storage-delegation-context-v1", "fixed_pins": fixed, "previous_pins_sequence": p.Trust.Sequence, "previous_manifest_sha256": p.Trust.ManifestHash, "previous_renewal_sequence": tr.RenewalSequence, "previous_renewal_sha256": tr.RenewalHash}
	b := Bundle{Policy: inputs["policy"], Backup: inputs["backup"], Restore: inputs["restore"], Renewal: inputs["renewal"]}
	out := map[string][]byte{"context.json": canonical(ctx), "backup.json": b.Backup, "restore.json": b.Restore, "renewal.json": b.Renewal, "plan.json": newPlan, "boundary.json": proof.Boundary}
	pair := decode(proof.Pair)
	for _, role := range []string{"source", "restored"} {
		s, _ := pair[role+"_receipt_b64"].(string)
		raw, e := base64.StdEncoding.Strict().DecodeString(s)
		if e != nil || len(raw) == 0 {
			return nil, invalidIssue
		}
		out["owner-"+role+".json"] = raw
	}
	if existing != nil {
		b.Manifest = existing
		if _, e := InspectSuccessor(b, tr, p.Now); e != nil {
			return nil, e
		}
	} else {
		if sign == nil {
			return nil, invalidIssue
		}
		b.Manifest, e = sealManifest(b, tr, p.Now, sign)
		if e != nil {
			return nil, e
		}
	}
	out["cycle-pins.json"] = b.Manifest
	return out, nil
}

func StoreFinal(folder string, files map[string][]byte) error {
	names := []string{"context.json", "backup.json", "restore.json", "renewal.json", "plan.json", "boundary.json", "owner-source.json", "owner-restored.json", "cycle-pins.json"}
	if len(files) != len(names) {
		return invalidIssue
	}
	for _, name := range names {
		if len(files[name]) == 0 {
			return invalidIssue
		}
	}
	return commitInputs(folder, names, files)
}

func (p Preparation) CheckPlan(priorPlan []byte) error {
	pins := object(decode(p.Previous.Manifest)["pins"])
	plan := decode(priorPlan)
	authority := object(plan["owner_generation"])
	m := object(decode(p.Previous.Policy)["mandate"])
	if len(plan) != 9 || digest(priorPlan) != pins["plan"] || plan["schema"] != "storage-recovery-plan-v3" || plan["instance_id"] != instance || plan["profile"] != "news" ||
		plan["boundary_key_id"] != "checkpoint-boundary" || plan["policy_key_id"] != "vm113-news-ru-storage-policy" || plan["support_key_id"] != "vm113-news-ru-storage-support" ||
		len(authority) != 7 || authority["authority_key_id"] != "vm113-owner-generation-v1" || authority["authority_public_key_sha256"] != digest(p.Generation) ||
		!bytes.Equal(canonical(plan["expected_writers"]), canonical(object(m["rules"])["expected_writers"])) || !bytes.Equal(canonical(plan["required_components"]), canonical(m["components"])) {
		return invalidIssue
	}
	return nil
}
