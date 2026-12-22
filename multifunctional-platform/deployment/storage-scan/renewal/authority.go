package renewal

import (
	"bytes"
	"crypto/ed25519"
	"encoding/base64"
	"errors"
)

// AuthorityProof binds the output of the fenced ledger transaction to
// the approved input hashes. The ledger floor is read independently.
type AuthorityProof struct {
	Job, Pair, Boundary, Issuance []byte
	OwnerGeneration, BoundaryKey  ed25519.PublicKey
	Floor                         int64
}

func (proof AuthorityProof) Check(b Bundle, expected Transition) error {
	bad := errors.New("RENEWAL_AUTHORITY_INVALID")
	j, p, x, i := decode(proof.Job), decode(proof.Pair), decode(proof.Boundary), decode(proof.Issuance)
	h := object(j["approved_hashes"])
	cp, _ := decode(b.Backup)["checkpoint_id"].(string)
	fence, _ := x["fence_id"].(string)
	floor := number(j["sequence_floor"])
	if floor < 1 || floor >= 1<<62 || proof.Floor != floor+2 || !checkpointName.MatchString(cp) || fence == "" || j["schema"] != "news-omv-checkpoint-job-v1" ||
		j["instance_id"] != instance || j["publication_authority"] != false || j["previous_renewal_sha256"] != expected.RenewalHash ||
		number(j["previous_renewal_sequence"]) != expected.RenewalSequence || j["renewal_sha256"] != digest(b.Renewal) ||
		j["archive_uuid"] != object(object(decode(b.Policy)["mandate"])["rules"])["archive_uuid"] ||
		len(h) != 11 || h["backup"] != digest(b.Backup) || h["restore"] != digest(b.Restore) || h["policy"] != digest(b.Policy) ||
		digest(proof.Boundary) != expected.Boundary || bytes.Equal(proof.OwnerGeneration, proof.BoundaryKey) ||
		!signed(x, proof.BoundaryKey, "checkpoint-boundary") || !signed(i, proof.BoundaryKey, "checkpoint-boundary") ||
		x["schema"] != "storage-checkpoint-boundary-v1" || i["schema"] != "storage-checkpoint-boundary-issuance-v1" ||
		i["boundary_sha256"] != expected.Boundary || i["capture_evidence_sha256"] != h["capture"] || i["writer_roster_sha256"] != h["roster"] ||
		p["schema"] != "storage-owner-generation-pair-v1" || p["authority_key_id"] != "vm113-owner-generation-v1" || number(p["sequence_floor"]) != floor ||
		p["restore_receipt_sha256"] != h["restore"] || p["owner_lock_sha256"] != h["owner_lock"] || p["deployment_sha256"] != h["deployment"] {
		return bad
	}
	for _, k := range append(append([]string{}, required...), "request", "owner_lock") {
		s, _ := h[k].(string)
		if !validPin.MatchString(s) {
			return bad
		}
	}
	for _, d := range []document{p, x, i} {
		if d["instance_id"] != instance || d["profile"] != "news" || d["checkpoint_id"] != cp || d["fence_id"] != fence {
			return bad
		}
	}
	for _, d := range []document{p, i} {
		if d["status"] != "verified_not_authorized" || d["runtime_admission"] != "not_performed" || number(d["source_sequence"]) != floor || number(d["restored_sequence"]) != floor+1 {
			return bad
		}
	}
	for _, d := range []document{x, i} {
		if d["backup_sha256"] != h["backup"] || d["restore_sha256"] != h["restore"] {
			return bad
		}
	}
	for n, role := range []string{"source", "restored"} {
		text, _ := p[role+"_receipt_b64"].(string)
		raw, e := base64.StdEncoding.Strict().DecodeString(text)
		if e != nil {
			return bad
		}
		d := decode(raw)
		if !signed(d, proof.OwnerGeneration, "vm113-owner-generation-v1") || d["schema"] != "storage-owner-generation-receipt-v1" ||
			d["instance_id"] != instance || d["profile"] != "news" || d["checkpoint_id"] != cp || d["fence_id"] != fence || d["role"] != role ||
			number(d["sequence"]) != floor+int64(n) || d["deployment_sha256"] != h["deployment"] || d["owner_lock_sha256"] != h["owner_lock"] ||
			d["runtime_sha256"] != h[role+"_runtime"] || p[role+"_runtime_sha256"] != d["runtime_sha256"] ||
			digest(raw) != p[role+"_receipt_sha256"] || digest(raw) != x[role+"_owner_generation"] || digest(raw) != i[role+"_owner_generation"] {
			return bad
		}
		if n == 0 && (d["source_receipt_sha256"] != nil || d["restore_receipt_sha256"] != nil) {
			return bad
		}
		if n == 1 && (d["source_receipt_sha256"] != p["source_receipt_sha256"] || d["restore_receipt_sha256"] != h["restore"]) {
			return bad
		}
	}
	return nil
}
