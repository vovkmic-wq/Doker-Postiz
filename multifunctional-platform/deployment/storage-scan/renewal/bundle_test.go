package renewal

import (
	"crypto/ed25519"
	"encoding/base64"
	"encoding/hex"
	"testing"
	"time"
)

func TestInspectSignedGeneration(t *testing.T) {
	owner, sk, _ := ed25519.GenerateKey(nil)
	verifier, vk, _ := ed25519.GenerateKey(nil)
	sign := func(d document, k ed25519.PrivateKey, id string) []byte {
		delete(d, "signature")
		d["signature"] = document{"algorithm": "Ed25519", "key_id": id, "value": base64.StdEncoding.EncodeToString(ed25519.Sign(k, canonical(d)))}
		return canonical(d)
	}
	now := time.Date(2026, 12, 20, 19, 0, 0, 0, time.UTC)
	rules := document{"profile": "news", "instance_id": instance, "allowed_operations": []string{"new_collection"}, "backup_max_age_seconds": 86400, "restore_max_age_seconds": 604800, "metric_max_age_seconds": 180, "volumes": []string{"data"}, "data_classes": []string{"news"}}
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
	b.Renewal = sign(document{"schema": "news-storage-renewal-v1", "sequence": 20, "mandate_sha256": mh, "backup_sha256": digest(b.Backup), "restore_sha256": digest(b.Restore)}, vk, "news-storage-verifier")
	p := document{"schema": "storage-cycle-pins-v3", "profile": "news", "instance_id": instance, "issued_at": now, "expires_at": now.Add(11 * time.Hour), "sequence": 20, "renewal_sequence": 20, "mandate_sha256": mh, "renewal_sha256": digest(b.Renewal), "pins": document{"backup": digest(b.Backup), "restore": digest(b.Restore), "policy": digest(b.Policy)}}
	b.Manifest = sign(p, vk, "news-storage-verifier")
	trust := Trust{owner, verifier, 20, digest(b.Manifest)}
	encoded := base64.StdEncoding.EncodeToString
	fields := document{"backup": encoded(b.Backup), "restore": encoded(b.Restore), "cycle-pins": encoded(b.Manifest), "renewal": encoded(b.Renewal)}
	wire := canonical(fields)
	if _, u, w, e := ReadEvidence(wire, b.Policy, digest(b.Policy), verifier, now); e != nil || u.ManifestHash != trust.ManifestHash || w.Deadline != now.Add(11*time.Hour) {
		t.Fatal("evidence", e)
	}
	for _, bad := range [][]byte{append([]byte(`{"backup":"",`), wire[1:]...), append(append([]byte{}, wire...), '0'), []byte("{}")} {
		if _, _, _, e := ReadEvidence(bad, b.Policy, digest(b.Policy), verifier, now); e == nil {
			t.Fatal("invalid bridge envelope accepted")
		}
	}
	if _, _, _, e := ReadEvidence(wire, b.Policy, digest(nil), verifier, now); e == nil {
		t.Fatal("wrong policy accepted")
	}
	fields["backup"] = encoded(b.Restore)
	if _, _, _, e := ReadEvidence(canonical(fields), b.Policy, digest(b.Policy), verifier, now); e == nil {
		t.Fatal("wrong backup accepted")
	}
	if _, err := Inspect(b, trust, now); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 8; i++ {
		x, u := b, trust
		switch i {
		case 0:
			u.Owner = verifier
		case 1:
			u.Verifier = owner
		case 2:
			u.Sequence++
		case 3:
			x.Manifest = sign(p, sk, "news-storage-verifier")
			u.ManifestHash = digest(x.Manifest)
		case 4:
			x.Policy = append([]byte(" "), x.Policy...)
		case 5:
			x.Restore = x.Backup
		case 6:
			x.Renewal = x.Manifest
		case 7:
			x.Backup = append([]byte(`{"state":"verified",`), x.Backup[1:]...)
		}
		if _, err := Inspect(x, u, now); err == nil {
			t.Fatal(i)
		}
	}
	if _, err := components([]any{"db"}, list(decode(b.Backup)["components"]), []any{document{"component_id": "db", "restored_fingerprint_sha256": digest(nil)}}); err == nil {
		t.Fatal("mismatched restore")
	}
}
