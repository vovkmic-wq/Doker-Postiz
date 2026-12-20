package main

import (
	"crypto/ed25519"
	"crypto/sha256"
	"crypto/x509"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"encoding/pem"
	"fmt"
	"news113/storage-scan/renewal"
	"os"
	"testing"
	"time"
)

type document = map[string]any

func digest(b []byte) string { return fmt.Sprintf("%x", sha256.Sum256(b)) }
func canonical(x any) []byte {
	b, e := json.Marshal(x)
	if e != nil {
		panic(e)
	}
	return b
}
func TestSchedule(t *testing.T) {
	owner, sk, _ := ed25519.GenerateKey(nil)
	verifier, vk, _ := ed25519.GenerateKey(nil)
	sign := func(d document, k ed25519.PrivateKey, id string) []byte {
		delete(d, "signature")
		d["signature"] = document{"algorithm": "Ed25519", "key_id": id, "value": base64.StdEncoding.EncodeToString(ed25519.Sign(k, canonical(d)))}
		return canonical(d)
	}
	now := time.Date(2026, 12, 20, 19, 0, 0, 0, time.UTC)
	rules := document{"profile": "news", "instance_id": "news-ru-production-vm113", "allowed_operations": []string{"new_collection"}, "backup_max_age_seconds": 86400, "restore_max_age_seconds": 604800, "metric_max_age_seconds": 180, "volumes": []string{"data"}, "data_classes": []string{"news"}}
	m := document{"schema": "news-storage-mandate-v1", "instance_id": "news-ru-production-vm113", "interval_seconds": 39600, "components": []string{"db"}, "rules": rules, "verifier_sha256": digest(verifier)}
	mh := digest(sign(m, sk, "news-storage-owner"))
	y := document{"schema": "storage-policy-v4", "mode": "runtime", "continuity_mode": "verified_news_renewals", "synthetic_only": false, "owner_public_key_hex": hex.EncodeToString(owner), "mandate": m}
	for k, v := range rules {
		y[k] = v
	}
	var b renewal.Bundle
	b.Policy = sign(y, sk, "vm113-news-ru-storage-policy")
	fingerprint := digest([]byte("db"))
	b.Backup = canonical(document{"schema": "storage-backup-receipt-v1", "instance_id": "news-ru-production-vm113", "profile": "news", "checkpoint_id": "sample", "state": "verified", "verified_at": now.Add(-time.Hour), "components": []document{{"component_id": "db", "byte_length": 285012504, "source_fingerprint_sha256": fingerprint}}})
	b.Restore = canonical(document{"schema": "storage-restore-receipt-v1", "instance_id": "news-ru-production-vm113", "profile": "news", "checkpoint_id": "sample", "state": "passed", "isolated": true, "paused": true, "verified_at": now.Add(-40 * time.Minute), "backup_receipt_sha256": digest(b.Backup), "components": []document{{"component_id": "db", "restored_fingerprint_sha256": fingerprint}}})
	b.Renewal = sign(document{"schema": "news-storage-renewal-v1", "sequence": 20, "mandate_sha256": mh, "backup_sha256": digest(b.Backup), "restore_sha256": digest(b.Restore)}, vk, "news-storage-verifier")
	p := document{"schema": "storage-cycle-pins-v3", "profile": "news", "instance_id": "news-ru-production-vm113", "issued_at": now, "expires_at": now.Add(11 * time.Hour), "sequence": 20, "renewal_sequence": 20, "mandate_sha256": mh, "renewal_sha256": digest(b.Renewal), "pins": document{"backup": digest(b.Backup), "restore": digest(b.Restore), "policy": digest(b.Policy)}}
	b.Manifest = sign(p, vk, "news-storage-verifier")

	public := func(k ed25519.PublicKey) []byte {
		der, e := x509.MarshalPKIXPublicKey(k)
		if e != nil {
			t.Fatal(e)
		}
		return pem.EncodeToMemory(&pem.Block{Type: "PUBLIC KEY", Bytes: der})
	}
	files := map[string][]byte{statePath: canonical(document{"sequence": 20, "manifest_sha256": digest(b.Manifest)}), "pins-trust/policy.pub.pem": public(owner), "pins-trust/verifier.pub.pem": public(verifier), "pins/cycle-pins.json": b.Manifest, "pins/renewal.json": b.Renewal, "admission/policy.json": b.Policy, "pins/backup.json": b.Backup, "pins/restore.json": b.Restore}
	read := func(name string) ([]byte, error) { return files[name], nil }
	d, e := schedule(read, now, false)
	if e != nil || d.Sequence != 20 || d.Action != "wait" || d.Status != "OK" || d.Checkpoint != "sample" {
		t.Fatal(d, e)
	}
	for _, tc := range []struct {
		at             time.Time
		verified       bool
		action, status string
	}{
		{d.Start.Add(-time.Microsecond), false, "wait", "OK"}, {d.Start, false, "start", "OK"}, {d.Start.Add(20 * time.Minute), false, "start", "CAPTURE_LATE"}, {d.Switch.Add(-15 * time.Minute), true, "continue", "SIGNER_LATE"}, {d.Switch, true, "continue", "RETRY_RESERVE_USED"}, {d.Deadline, false, "start", "EXPIRED"}} {
		got, e := schedule(read, tc.at, tc.verified)
		if got.Diagnostic.Code == "" || !got.Diagnostic.Deadline.Equal(d.Deadline) ||
			(tc.status == "EXPIRED" && (!got.Diagnostic.Urgent || got.Diagnostic.Code != "EXPIRED")) ||
			(tc.verified && got.Diagnostic.Stage != "transfer") {
			t.Fatal(tc, got.Diagnostic)
		}
		if e != nil || got.Action != tc.action || got.Status != tc.status || !got.Warn {
			t.Fatal(tc, got, e)
		}
	}
	for name := range files {
		old := files[name]
		files[name] = nil
		if _, e := schedule(read, now, false); e == nil {
			t.Fatal(name)
		}
		files[name] = old
	}
	for _, target := range []string{statePath, "pins/cycle-pins.json"} {
		n := 0
		_, e := schedule(func(name string) ([]byte, error) {
			if name == target {
				n++
				if n == 2 {
					return []byte("{}"), nil
				}
			}
			return read(name)
		}, now, false)
		if e == nil || e.Error() != "NEWS_BACKUP_GENERATION_CHANGED" {
			t.Fatal(target, e)
		}
	}
	bad := append([]byte(`{"sequence":2,`), files[statePath][1:]...)
	if _, e := trustState(bad); e == nil {
		t.Fatal("duplicate sequence")
	}
}
func TestReadFile(t *testing.T) {
	dir := t.TempDir()
	root, e := os.OpenRoot(dir)
	if e != nil {
		t.Fatal(e)
	}
	defer root.Close()
	if e = os.Mkdir(dir+"/sub", 0700); e != nil {
		t.Fatal(e)
	}
	if e = os.Symlink("sub", dir+"/alias"); e != nil {
		t.Fatal(e)
	}
	if e = os.WriteFile(dir+"/sub/key", []byte("ok"), 0600); e != nil {
		t.Fatal(e)
	}
	if e = os.Symlink("key", dir+"/sub/link"); e != nil {
		t.Fatal(e)
	}
	if _, e = readFile(root, "alias/key"); e == nil {
		t.Fatal("directory symlink accepted")
	}
	if _, e = readFile(root, "sub/link"); e == nil {
		t.Fatal("symlink accepted")
	}
	if _, e = readFile(root, "sub/key"); e != nil {
		t.Fatal(e)
	}
}
