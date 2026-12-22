package renewal

import (
	"crypto/ed25519"
	"encoding/base64"
	"errors"
	"regexp"
)

var errRequest = errors.New("RENEWAL_REQUEST_INVALID")
var requestID = regexp.MustCompile("^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")

// Reservation accepts only the normalized owner request, bound to the
// independently approved input digest and the previously checked ledger.
func Reservation(raw []byte, approved string, key ed25519.PublicKey) (LedgerPair, error) {
	r := decode(raw)
	a, z := object(r["source_payload"]), object(r["restored_payload_template"])
	field := func(k string) string { s, _ := r[k].(string); return s }
	p := LedgerPair{ID: field("request_id"), Authority: field("authority_key_id"), Instance: field("expected_instance_id"), Profile: field("expected_profile"), Input: digest(raw), Request: append([]byte(nil), raw...), State: "reserved", Reservation: field("expected_ledger_head_sha256"), Source: number(a["sequence"]), Restored: number(z["sequence"])}
	if len(r) != 18 || p.Input != approved || !requestID.MatchString(p.ID) || !requestID.MatchString(field("expected_fence_id")) ||
		!checkpointName.MatchString(field("expected_checkpoint_id")) || p.Source != number(r["sequence_floor"]) || p.Restored != p.Source+1 ||
		a["source_receipt_sha256"] != nil || z["source_receipt_sha256"] != nil || a["restore_receipt_sha256"] != nil ||
		field("expected_source_runtime_sha256") == field("expected_restored_runtime_sha256") {
		return LedgerPair{}, errRequest
	}
	for _, k := range []string{"expected_owner_lock_sha256", "expected_deployment_sha256", "expected_source_runtime_sha256", "expected_restored_runtime_sha256"} {
		if !validPin.MatchString(field(k)) {
			return LedgerPair{}, errRequest
		}
	}
	for role, d := range map[string]document{"source": a, "restored": z} {
		if len(d) != 12 || d["schema"] != "storage-owner-generation-receipt-v1" || d["role"] != role || d["runtime_sha256"] != field("expected_"+role+"_runtime_sha256") {
			return LedgerPair{}, errRequest
		}
		for _, k := range []string{"source_receipt_sha256", "restore_receipt_sha256"} {
			if _, ok := d[k]; !ok {
				return LedgerPair{}, errRequest
			}
		}
	}
	if _, err := p.Verify(key); err != nil {
		return LedgerPair{}, err
	}
	return p, nil
}

// IssuePair is called inside the ledger write transaction only after the
// exact reservation and both sequence slots have been read back.
func IssuePair(raw []byte, approved string, key ed25519.PublicKey, sign func([]byte) ([]byte, error)) (LedgerPair, error) {
	p, err := Reservation(raw, approved, key)
	if err != nil {
		return LedgerPair{}, err
	}
	r := decode(p.Request)
	out := document{"schema": "storage-owner-generation-pair-v1", "request_id": p.ID, "authority_key_id": p.Authority,
		"source_sequence": p.Source, "restored_sequence": p.Restored, "sequence_floor": p.Source, "status": "verified_not_authorized",
		"runtime_admission": "not_performed", "rollback_protection": "not_provided"}
	for _, k := range []string{"owner_lock_sha256", "fence_id", "checkpoint_id", "deployment_sha256", "instance_id", "profile", "source_runtime_sha256", "restored_runtime_sha256"} {
		out[k] = r["expected_"+k]
	}
	for i, role := range []string{"source", "restored"} {
		payload := object(r["source_payload"])
		if i == 1 {
			payload = object(r["restored_payload_template"])
			payload["source_receipt_sha256"] = out["source_receipt_sha256"]
			out["restore_receipt_sha256"] = payload["restore_receipt_sha256"]
		}
		sig, e := sign(canonical(payload))
		if e != nil {
			return LedgerPair{}, e
		}
		payload["signature"] = document{"algorithm": "Ed25519", "key_id": p.Authority, "value": base64.StdEncoding.EncodeToString(sig)}
		if !signed(payload, key, p.Authority) {
			return LedgerPair{}, errRequest
		}
		receipt := canonical(payload)
		out[role+"_receipt_b64"] = base64.StdEncoding.EncodeToString(receipt)
		out[role+"_receipt_sha256"] = digest(receipt)
	}
	p.State = "issued"
	p.Result = canonical(out)
	h := digest(p.Result)
	p.ResultHash = &h
	if _, e := p.Verify(key); e != nil {
		return LedgerPair{}, e
	}
	return p, nil
}
