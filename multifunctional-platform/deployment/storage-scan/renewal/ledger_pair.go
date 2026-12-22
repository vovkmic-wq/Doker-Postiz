package renewal

import (
	"bytes"
	"crypto/ed25519"
	"crypto/x509"
	"encoding/base64"
	"encoding/pem"
	"errors"
)

type LedgerPair struct {
	ID, Authority, Instance, Profile, Input, State, Reservation string
	Source, Restored                                            int64
	Request, Result                                             []byte
	ResultHash                                                  *string
}

func (p LedgerPair) Verify(key ed25519.PublicKey) ([2]*string, error) {
	var slots [2]*string
	bad := errors.New("RENEWAL_PAIR_CORRUPT")
	r := decode(p.Request)
	if p.Authority != "vm113-owner-generation-v1" || p.Instance != instance || p.Profile != "news" || r["schema"] != "storage-owner-generation-issue-request-v1" ||
		r["request_id"] != p.ID || r["authority_key_id"] != p.Authority || r["expected_instance_id"] != p.Instance || r["expected_profile"] != p.Profile ||
		digest(p.Request) != p.Input || !validPin.MatchString(p.Reservation) || p.Source < 1 || p.Restored <= p.Source || number(r["sequence_floor"]) < 1 || number(r["sequence_floor"]) > p.Source ||
		r["authority_public_key_sha256"] != digest(key) {
		return slots, bad
	}
	unbase := func(x any) []byte {
		s, _ := x.(string)
		b, e := base64.StdEncoding.Strict().DecodeString(s)
		if e != nil || s != base64.StdEncoding.EncodeToString(b) {
			return nil
		}
		return b
	}
	block, tail := pem.Decode(unbase(r["authority_public_key_pem_b64"]))
	if block == nil || len(tail) != 0 {
		return slots, bad
	}
	pub, e := x509.ParsePKIXPublicKey(block.Bytes)
	trusted, ok := pub.(ed25519.PublicKey)
	if e != nil || !ok || !bytes.Equal(trusted, key) {
		return slots, bad
	}
	a, z := object(r["source_payload"]), object(r["restored_payload_template"])
	restore := unbase(r["restore_receipt_b64"])
	if len(restore) == 0 || z["restore_receipt_sha256"] != digest(restore) || number(a["sequence"]) != p.Source || number(z["sequence"]) != p.Restored {
		return slots, bad
	}
	for _, k := range []string{"owner_lock_sha256", "fence_id", "checkpoint_id", "deployment_sha256", "instance_id", "profile"} {
		expected, ok := r["expected_"+k].(string)
		if !ok || expected == "" || expected != a[k] || expected != z[k] {
			return slots, bad
		}
	}
	for role, payload := range map[string]document{"source": a, "restored": z} {
		expected, ok := r["expected_"+role+"_runtime_sha256"].(string)
		if !ok || !validPin.MatchString(expected) || payload["runtime_sha256"] != expected {
			return slots, bad
		}
	}
	if p.State == "reserved" && p.Result == nil && p.ResultHash == nil {
		return slots, nil
	}
	if p.State != "issued" || p.ResultHash == nil || digest(p.Result) != *p.ResultHash {
		return slots, bad
	}
	pair := decode(p.Result)
	if len(pair) != 22 || pair["request_id"] != p.ID || pair["schema"] != "storage-owner-generation-pair-v1" ||
		pair["authority_key_id"] != p.Authority || pair["runtime_admission"] != "not_performed" || pair["rollback_protection"] != "not_provided" ||
		pair["status"] != "verified_not_authorized" || number(pair["sequence_floor"]) != number(r["sequence_floor"]) || pair["restore_receipt_sha256"] != digest(restore) {
		return slots, bad
	}
	for _, k := range []string{"owner_lock_sha256", "fence_id", "checkpoint_id", "deployment_sha256", "instance_id", "profile", "source_runtime_sha256", "restored_runtime_sha256"} {
		expected, ok := r["expected_"+k].(string)
		if !ok || pair[k] != expected {
			return slots, bad
		}
	}
	for i, role := range []string{"source", "restored"} {
		raw := unbase(pair[role+"_receipt_b64"])
		receipt := decode(raw)
		template := a
		if i == 1 {
			template = z
			template["source_receipt_sha256"] = *slots[0]
		}
		h := digest(raw)
		sequence := [2]int64{p.Source, p.Restored}[i]
		if !signed(receipt, key, p.Authority) || receipt["role"] != role ||
			number(receipt["sequence"]) != sequence || number(pair[role+"_sequence"]) != sequence || pair[role+"_receipt_sha256"] != h {
			return slots, bad
		}
		delete(receipt, "signature")
		if !bytes.Equal(canonical(receipt), canonical(template)) {
			return slots, bad
		}
		slots[i] = &h
	}
	return slots, nil
}
