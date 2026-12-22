package renewal

import (
	"crypto/ed25519"
	"encoding/base64"
	"encoding/hex"
	"testing"
	"time"
)

func TestInspectSuccessor(t *testing.T) {
	owner, sk, _ := ed25519.GenerateKey(nil)
	verifier, vk, _ := ed25519.GenerateKey(nil)
	sign := func(d document, k ed25519.PrivateKey, id string) []byte {
		delete(d, "signature")
		d["signature"] = document{"algorithm": "Ed25519", "key_id": id, "value": base64.StdEncoding.EncodeToString(ed25519.Sign(k, canonical(d)))}
		return canonical(d)
	}
	now := time.Date(2026, 12, 20, 19, 0, 0, 0, time.UTC)
	rules := document{"profile": "news", "instance_id": instance, "publication_authority": false, "observer_image_digest": "sha256:" + digest([]byte("observer")), "allowed_operations": []string{"new_collection", "new_preparation", "new_send"}, "backup_max_age_seconds": 86400, "restore_max_age_seconds": 604800, "metric_max_age_seconds": 180, "volumes": []string{"data"}, "data_classes": []string{"news"}}
	m := document{"schema": "news-storage-mandate-v1", "instance_id": instance, "interval_seconds": 39600, "components": []string{"db"}, "rules": rules, "verifier_sha256": digest(verifier)}
	mh := digest(sign(m, sk, "news-storage-owner"))
	y := document{"schema": "storage-policy-v4", "mode": "runtime", "continuity_mode": "verified_news_renewals", "synthetic_only": false, "owner_public_key_hex": hex.EncodeToString(owner), "mandate": m}
	for k, v := range rules {
		y[k] = v
	}
	var b Bundle
	b.Policy = sign(y, sk, "vm113-news-ru-storage-policy")
	fingerprint := digest([]byte("db"))
	b.Backup = canonical(document{"schema": "storage-backup-receipt-v1", "instance_id": instance, "profile": "news", "checkpoint_id": "sample", "state": "verified", "verified_at": now.Add(-time.Hour), "components": []document{{"component_id": "db", "byte_length": 285012504, "source_fingerprint_sha256": fingerprint}}})
	b.Restore = canonical(document{"schema": "storage-restore-receipt-v1", "instance_id": instance, "profile": "news", "checkpoint_id": "sample", "state": "passed", "isolated": true, "paused": true, "verified_at": now.Add(-40 * time.Minute), "backup_receipt_sha256": digest(b.Backup), "components": []document{{"component_id": "db", "restored_fingerprint_sha256": fingerprint}}})
	prev := Transition{Current: Trust{owner, verifier, 20, digest([]byte("previous manifest"))}, RenewalSequence: 8, RenewalHash: digest([]byte("previous renewal")), Policy: digest(b.Policy), Tables: digest([]byte("tables")), Plan: digest([]byte("plan")), Readiness: digest([]byte("ready")), Boundary: digest([]byte("boundary")), Project: "news", PolicyKeyID: "vm113-news-ru-storage-policy", LastBackup: now.Add(-9 * time.Hour)}
	b.Renewal = sign(document{"schema": "news-storage-renewal-v1", "sequence": 9, "previous_sha256": prev.RenewalHash, "mandate_sha256": mh, "backup_sha256": digest(b.Backup), "restore_sha256": digest(b.Restore)}, vk, "news-storage-verifier")
	p := document{"schema": "storage-cycle-pins-v3", "profile": "news", "instance_id": instance, "project": "news", "image_digest": rules["observer_image_digest"], "policy_key_id": prev.PolicyKeyID, "issued_at": now, "expires_at": now.Add(11 * time.Hour), "previous_manifest_sha256": prev.Current.ManifestHash, "sequence": 21, "renewal_sequence": 9, "mandate_sha256": mh, "renewal_sha256": digest(b.Renewal), "pins": document{"backup": digest(b.Backup), "restore": digest(b.Restore), "policy": prev.Policy, "tables": prev.Tables, "plan": prev.Plan, "readiness": prev.Readiness, "boundary": prev.Boundary}}
	b.Manifest = sign(p, vk, "news-storage-verifier")
	if _, err := InspectSuccessor(b, prev, now); err != nil {
		t.Fatal("valid early renewal", err)
	}
	for _, change := range []func(*Transition){
		func(x *Transition) { x.Current.Sequence-- }, func(x *Transition) { x.Current.ManifestHash = x.Policy },
		func(x *Transition) { x.RenewalSequence++ }, func(x *Transition) { x.RenewalHash = x.Policy },
		func(x *Transition) { x.Boundary = x.Plan }, func(x *Transition) { x.LastBackup = now.Add(-time.Hour) },
		func(x *Transition) { x.PolicyExpires = now.Add(time.Hour) }, func(x *Transition) { x.Current.Verifier = owner },
	} {
		bad := prev
		change(&bad)
		if _, err := InspectSuccessor(b, bad, now); err == nil {
			t.Fatal("accepted wrong predecessor or scope")
		}
	}
	// The backup predates issuance by an hour, so its next scheduled
	// replacement is due one hour before the signed manifest expires.
	due, expiry := now.Add(10*time.Hour), now.Add(11*time.Hour)
	for _, when := range []time.Time{due, due.Add(30 * time.Minute), expiry.Add(-time.Microsecond)} {
		w, err := InspectSuccessor(b, prev, when)
		if err != nil || !w.Deadline.Equal(expiry) {
			t.Errorf("valid signed renewal at %v: deadline %v, error %v", when, w.Deadline, err)
		}
	}
	for _, issued := range []time.Time{due, due.Add(time.Microsecond)} {
		late := b
		body := decode(b.Manifest)
		body["issued_at"] = issued
		late.Manifest = sign(body, vk, "news-storage-verifier")
		if _, err := InspectSuccessor(late, prev, issued); err == nil || err.Error() != "STORAGE_CHECKPOINT_NOT_ADVANCED" {
			t.Errorf("late issuance at %v: %v", issued, err)
		}
	}
	for _, when := range []time.Time{now.Add(-time.Second), expiry, expiry.Add(time.Microsecond)} {
		if _, err := InspectSuccessor(b, prev, when); err == nil {
			t.Fatal("invalid clock", when)
		}
	}
	p["expires_at"] = now.Add(11*time.Hour + time.Second)
	b.Manifest = sign(p, vk, "news-storage-verifier")
	if _, err := InspectSuccessor(b, prev, now); err == nil {
		t.Fatal("excess signed lifetime")
	}
}
