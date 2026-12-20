package renewal

import (
	"crypto/ed25519"
	"encoding/base64"
	"encoding/hex"
	"testing"
	"time"
)

func TestValidateCurrent(t *testing.T) {
	owner, o, _ := ed25519.GenerateKey(nil)
	verifier, v, _ := ed25519.GenerateKey(nil)
	generation, g, _ := ed25519.GenerateKey(nil)
	boundary, b, _ := ed25519.GenerateKey(nil)
	sign := func(d document, k ed25519.PrivateKey, id string) []byte {
		delete(d, "signature")
		d["signature"] = document{"algorithm": "Ed25519", "key_id": id, "value": base64.StdEncoding.EncodeToString(ed25519.Sign(k, canonical(d)))}
		return canonical(d)
	}
	now := time.Date(2026, 12, 20, 19, 0, 0, 0, time.UTC)
	cp := "news-vm113-111122223333"
	f := map[string][]byte{}
	ids := []string{"db"}
	writers := []string{"rss"}
	rules := document{"profile": "news", "instance_id": instance, "publication_authority": false, "expected_writers": writers, "observer_image_digest": "sha256:" + digest(nil), "allowed_operations": []string{"new_collection", "new_preparation", "new_send"}, "backup_max_age_seconds": 86400, "restore_max_age_seconds": 604800, "metric_max_age_seconds": 180, "volumes": []string{"data"}, "data_classes": []string{"news"}}
	m := document{"schema": "news-storage-mandate-v1", "instance_id": instance, "interval_seconds": 39600, "components": ids, "rules": rules, "verifier_sha256": digest(verifier)}
	mh := digest(sign(m, o, "news-storage-owner"))
	y := document{"schema": "storage-policy-v4", "mode": "runtime", "continuity_mode": "verified_news_renewals", "synthetic_only": false, "owner_public_key_hex": hex.EncodeToString(owner), "mandate": m}
	for k, x := range rules {
		y[k] = x
	}
	policy := sign(y, o, "vm113-news-ru-storage-policy")
	start, end := now.Add(-3*time.Minute), now.Add(-2*time.Minute)
	f["backup"] = canonical(document{"schema": "storage-backup-receipt-v1", "instance_id": instance, "profile": "news", "checkpoint_id": cp, "state": "verified", "verified_at": end, "components": []document{{"component_id": "db", "byte_length": 1234, "source_fingerprint_sha256": digest(nil)}}})
	f["restore"] = canonical(document{"schema": "storage-restore-receipt-v1", "instance_id": instance, "profile": "news", "checkpoint_id": cp, "state": "passed", "isolated": true, "paused": true, "verified_at": now.Add(-time.Minute), "backup_receipt_sha256": digest(f["backup"]), "components": []document{{"component_id": "db", "restored_fingerprint_sha256": digest(nil)}}})
	auth := document{"authority_key_id": "vm113-owner-generation-v1", "authority_public_key_sha256": digest(generation), "sequence_floor": 31, "owner_lock_sha256": digest(nil), "deployment_sha256": digest(nil)}
	for i, role := range []string{"source", "restored"} {
		h := digest([]byte(role))
		auth[role+"_runtime_sha256"] = h
		d := document{"schema": "storage-owner-generation-receipt-v1", "instance_id": instance, "profile": "news", "checkpoint_id": cp, "fence_id": "fence-" + cp, "role": role, "sequence": 31 + i, "deployment_sha256": digest(nil), "owner_lock_sha256": digest(nil), "runtime_sha256": h, "source_receipt_sha256": nil, "restore_receipt_sha256": nil}
		if i == 1 {
			d["source_receipt_sha256"] = digest(f["owner-source"])
			d["restore_receipt_sha256"] = digest(f["restore"])
		}
		f["owner-"+role] = sign(d, g, "vm113-owner-generation-v1")
	}
	f["plan"] = canonical(document{"schema": "storage-recovery-plan-v3", "instance_id": instance, "profile": "news", "boundary_key_id": "checkpoint-boundary", "policy_key_id": "vm113-news-ru-storage-policy", "support_key_id": "vm113-news-ru-storage-support", "required_components": ids, "expected_writers": writers, "owner_generation": auth})
	edge := document{"schema": "storage-checkpoint-boundary-v1", "instance_id": instance, "profile": "news", "checkpoint_id": cp, "fence_id": "fence-" + cp, "backup_sha256": digest(f["backup"]), "restore_sha256": digest(f["restore"]), "source_owner_generation": digest(f["owner-source"]), "restored_owner_generation": digest(f["owner-restored"]), "opened_at": start, "closed_at": end, "writers": writers, "captures": []document{{"component_id": "db", "started_at": start, "finished_at": end}}}
	f["boundary"] = sign(edge, b, "checkpoint-boundary")
	f["renewal"] = sign(document{"schema": "news-storage-renewal-v1", "sequence": 9, "previous_sha256": digest(nil), "mandate_sha256": mh, "backup_sha256": digest(f["backup"]), "restore_sha256": digest(f["restore"])}, v, "news-storage-verifier")
	check := func(floor int, clock time.Time) error {
		fixed := document{"policy": digest(policy), "tables": digest(nil), "readiness": digest(nil), "plan": digest(f["plan"]), "boundary": digest(f["boundary"])}
		f["context"] = canonical(document{"schema": "news-storage-delegation-context-v1", "fixed_pins": fixed, "previous_pins_sequence": floor, "previous_manifest_sha256": digest(nil), "previous_renewal_sequence": 8, "previous_renewal_sha256": digest(nil)})
		fixed["backup"] = digest(f["backup"])
		fixed["restore"] = digest(f["restore"])
		f["cycle-pins"] = sign(document{"schema": "storage-cycle-pins-v3", "profile": "news", "instance_id": instance, "project": "news", "image_digest": rules["observer_image_digest"], "policy_key_id": "vm113-news-ru-storage-policy", "issued_at": now, "expires_at": now.Add(11 * time.Hour), "previous_manifest_sha256": digest(nil), "sequence": 20, "renewal_sequence": 9, "mandate_sha256": mh, "renewal_sha256": digest(f["renewal"]), "pins": fixed}, v, "news-storage-verifier")
		recv := Receiver{Previous: Bundle{f["cycle-pins"], f["renewal"], policy, f["backup"], f["restore"]}, Trust: Trust{owner, verifier, 20, digest(f["cycle-pins"])}, PriorPlan: f["plan"], Generation: generation, Boundary: boundary}
		return recv.ValidateCurrent(f, clock)
	}
	for _, clock := range []time.Time{now, now.Add(30 * time.Hour)} {
		if e := check(19, clock); e != nil {
			t.Fatal(clock, e)
		}
	}
	if check(18, now) == nil || check(19, now.Add(-time.Second)) == nil {
		t.Fatal("invalid context or clock")
	}
	edge["closed_at"] = now
	f["boundary"] = sign(edge, b, "checkpoint-boundary")
	if check(19, now) == nil {
		t.Fatal("wrong capture interval")
	}
	edge["closed_at"] = end
	d := decode(f["owner-restored"])
	d["role"] = "source"
	f["owner-restored"] = sign(d, g, "vm113-owner-generation-v1")
	edge["restored_owner_generation"] = digest(f["owner-restored"])
	f["boundary"] = sign(edge, b, "checkpoint-boundary")
	if check(19, now) == nil {
		t.Fatal("wrong owner role")
	}
}
