package renewal

import (
	"bytes"
	"crypto/ed25519"
	"encoding/base64"
	"time"
)

// SealBoundary requires the exact committed pair. The caller must additionally
// verify archive recovery and hold the issuer lock throughout the operation.
func SealBoundary(job []byte, pin, head, archive string, floor int64, prior Transition, now time.Time, files map[string][]byte, pair []byte, generation, boundary ed25519.PublicKey, sign func([]byte) ([]byte, error)) (AuthorityProof, error) {
	var zero AuthorityProof
	keys := map[string]bool{}
	for _, k := range []ed25519.PublicKey{generation, boundary, prior.Current.Owner, prior.Current.Verifier} {
		if len(k) != ed25519.PublicKeySize || keys[string(k)] {
			return zero, invalidIssue
		}
		keys[string(k)] = true
	}
	if err := CheckJob(job, pin, head, archive, floor, prior, now, files, generation); err != nil {
		return zero, err
	}
	p, err := Reservation(files["request"], digest(files["request"]), generation)
	if err != nil {
		return zero, err
	}
	h := digest(pair)
	p.State, p.Result, p.ResultHash = "issued", pair, &h
	slots, err := p.Verify(generation)
	if err != nil {
		return zero, err
	}
	cp, _ := decode(files["backup"])["checkpoint_id"].(string)
	capture, err := inspectCapture(files["capture"], files["roster"], cp, object(decode(files["policy"])["mandate"]))
	if err != nil {
		return zero, err
	}
	issued := stamp(decode(job)["issued_at"])
	if stamp(capture.closed).After(issued) || stamp(capture.closed).After(stamp(decode(files["backup"])["verified_at"])) || sign == nil {
		return zero, invalidIssue
	}
	seal := func(d document) ([]byte, error) {
		raw := canonical(d)
		signature, err := sign(bytes.Clone(raw))
		if err != nil {
			return nil, err
		}
		if !ed25519.Verify(boundary, raw, signature) {
			return nil, invalidIssue
		}
		d["signature"] = document{"algorithm": "Ed25519", "key_id": "checkpoint-boundary", "value": base64.StdEncoding.EncodeToString(signature)}
		return canonical(d), nil
	}
	common := document{"instance_id": instance, "profile": "news", "checkpoint_id": cp, "fence_id": "fence-" + cp, "backup_sha256": digest(files["backup"]), "restore_sha256": digest(files["restore"]), "source_owner_generation": *slots[0], "restored_owner_generation": *slots[1]}
	b := document{"schema": "storage-checkpoint-boundary-v1", "opened_at": capture.opened, "closed_at": capture.closed, "writers": capture.writers, "captures": capture.times}
	for k, v := range common {
		b[k] = v
	}
	raw, err := seal(b)
	if err != nil {
		return zero, err
	}
	i := document{"schema": "storage-checkpoint-boundary-issuance-v1", "status": "verified_not_authorized", "boundary_sha256": digest(raw), "capture_evidence_sha256": digest(files["capture"]), "writer_roster_sha256": digest(files["roster"]), "required_components_sha256": digest(canonical(capture.components)), "source_sequence": floor, "restored_sequence": floor + 1, "issued_at": utcStamp(issued), "trusted_pin_provenance": "caller_supplied_unverified", "external_writer_exclusion": "not_proven", "runtime_admission": "not_performed"}
	for k, v := range common {
		i[k] = v
	}
	issuance, err := seal(i)
	if err != nil {
		return zero, err
	}
	proof := AuthorityProof{Job: job, Pair: pair, Boundary: raw, Issuance: issuance, OwnerGeneration: generation, BoundaryKey: boundary, Floor: floor + 2}
	prior.Boundary = digest(raw)
	if err := proof.Check(Bundle{Policy: files["policy"], Backup: files["backup"], Restore: files["restore"], Renewal: files["renewal"]}, prior); err != nil {
		return zero, err
	}
	return proof, nil
}
