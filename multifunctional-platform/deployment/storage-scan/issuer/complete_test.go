package main

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/x509"
	"database/sql"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"encoding/pem"
	"news113/storage-scan/renewal"
	"os"
	"strings"
	"testing"
	"time"
)

// Run only in an empty disposable container with fixed tmpfs mounts and
// /archive/db.dump bound read-only. Never mount a live signing directory.
func TestDisposableComplete(t *testing.T) {
	if os.Getenv("NEWS_DISPOSABLE_ISSUER") != "yes" {
		t.Skip("requires disposable signing mounts")
	}
	for _, dir := range []string{"/inputs", "/issued", "/out", "/previous", "/secrets", "/ledger", "/scratch"} {
		entries, e := os.ReadDir(dir)
		if e != nil || len(entries) != 0 {
			t.Fatal("not empty", dir)
		}
	}
	type doc = map[string]any
	enc := base64.StdEncoding.EncodeToString
	raw := func(v any) []byte {
		b, e := json.Marshal(v)
		if e != nil {
			t.Fatal(e)
		}
		return b
	}
	write := func(name string, v []byte) {
		if e := os.WriteFile(name, v, 0600); e != nil {
			t.Fatal(e)
		}
	}
	makeKey := func(role string) ed25519.PrivateKey {
		_, sk, e := ed25519.GenerateKey(nil)
		if e != nil {
			t.Fatal(e)
		}
		if role != "" {
			der, e := x509.MarshalPKCS8PrivateKey(sk)
			if e != nil {
				t.Fatal(e)
			}
			write("/secrets/"+role+".pem", pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: der}))
		}
		return sk
	}
	pub := func(sk ed25519.PrivateKey) ed25519.PublicKey { return sk.Public().(ed25519.PublicKey) }
	owner, v, g, b := makeKey(""), makeKey("renewal_verifier"), makeKey("owner_generation"), makeKey("checkpoint_boundary")
	sign := func(d doc, k ed25519.PrivateKey, id string) []byte {
		sig := ed25519.Sign(k, raw(d))
		d["signature"] = doc{"algorithm": "Ed25519", "key_id": id, "value": enc(sig)}
		return raw(d)
	}
	t.Setenv("GENERATION_PUBLIC", enc(pub(g)))
	t.Setenv("VERIFIER_PUBLIC", enc(pub(v)))
	t.Setenv("BOUNDARY_PUBLIC", enc(pub(b)))
	t.Setenv("ARCHIVE_UUID", "test")
	now := time.Now().UTC().Truncate(time.Second)
	at := func(d time.Duration) string { return now.Add(d).Format(time.RFC3339) }
	const instance = "news-ru-production-vm113"
	const cp = "news-vm113-111111111111"
	t.Setenv("CHECKPOINT_ID", cp)
	rules := doc{"instance_id": instance, "profile": "news", "allowed_operations": []string{"new_collection", "new_preparation", "new_send"}, "backup_max_age_seconds": 86400, "restore_max_age_seconds": 604800, "metric_max_age_seconds": 180, "volumes": []string{"data"}, "data_classes": []string{"news"}, "publication_authority": false, "archive_uuid": "test", "expected_writers": []string{"rss"}, "observer_image_digest": "sha256:" + hash(nil)}
	ids := []string{"db"}
	m := doc{"schema": "news-storage-mandate-v1", "instance_id": instance, "rules": rules, "components": ids, "interval_seconds": 39600, "verifier_sha256": hash(pub(v))}
	mh := hash(sign(m, owner, "news-storage-owner"))
	y := doc{"schema": "storage-policy-v4", "mode": "runtime", "continuity_mode": "verified_news_renewals", "synthetic_only": false, "owner_public_key_hex": hex.EncodeToString(pub(owner)), "mandate": m}
	for k, x := range rules {
		y[k] = x
	}
	policy := sign(y, owner, "vm113-news-ru-storage-policy")
	t.Setenv("POLICY_SHA256", hash(policy))
	path := "/ledger/ledger.sqlite3"
	db, e := sql.Open("sqlite", path)
	if e != nil {
		t.Fatal(e)
	}
	for _, q := range []string{pairSQL, slotSQL, "PRAGMA user_version=1", "PRAGMA application_id=0x534F4731"} {
		if _, e = db.Exec(strings.TrimSpace(q)); e != nil {
			t.Fatal(e)
		}
	}
	if db.Close() != nil || os.Chmod(path, 0600) != nil {
		t.Fatal("db")
	}
	state := func() Snapshot {
		s, e := readOnly(context.Background(), path, pub(g))
		if e != nil {
			t.Fatal(e)
		}
		return s
	}
	seed := request(t, pub(g), state().Head, "seed", 1)
	if _, e := (transaction{path, pub(g), seed, hash(seed)}).finish(context.Background(), func(msg []byte) ([]byte, error) { return ed25519.Sign(g, msg), nil }); e != nil {
		t.Fatal(e)
	}
	plan := raw(doc{"schema": "storage-recovery-plan-v3", "instance_id": instance, "profile": "news", "boundary_key_id": "checkpoint-boundary", "support_key_id": "vm113-news-ru-storage-support", "policy_key_id": "vm113-news-ru-storage-policy", "required_components": ids, "expected_writers": []string{"rss"}, "owner_generation": doc{"authority_key_id": "vm113-owner-generation-v1", "authority_public_key_sha256": hash(pub(g)), "deployment_sha256": hash(nil), "owner_lock_sha256": hash(nil), "source_runtime_sha256": hash(nil), "restored_runtime_sha256": hash(nil), "sequence_floor": 1}})
	write("/previous/plan.json", plan)
	artifact := []byte("original")
	receipts := func(id string, d time.Duration) ([]byte, []byte, []doc) {
		a := raw(doc{"schema": "storage-backup-receipt-v1", "instance_id": instance, "profile": "news", "state": "verified", "checkpoint_id": id, "verified_at": at(d), "components": []doc{{"component_id": "db", "artifact": "db.dump", "sha256": hash(artifact), "byte_length": len(artifact), "source_fingerprint_sha256": hash(artifact)}}})
		comps := []doc{{"component_id": "db", "restored_fingerprint_sha256": hash(artifact)}}
		z := raw(doc{"schema": "storage-restore-receipt-v1", "instance_id": instance, "profile": "news", "state": "passed", "checkpoint_id": id, "verified_at": at(d + time.Minute), "components": comps, "backup_receipt_sha256": hash(a), "isolated": true, "paused": true})
		return a, z, comps
	}
	a, z, _ := receipts("news-vm113-000000000000", -10*time.Hour-time.Minute*50)
	r := sign(doc{"schema": "news-storage-renewal-v1", "sequence": 20, "previous_sha256": hash(nil), "mandate_sha256": mh, "backup_sha256": hash(a), "restore_sha256": hash(z)}, v, "news-storage-verifier")
	old := sign(doc{"schema": "storage-cycle-pins-v3", "instance_id": instance, "profile": "news", "project": "news", "policy_key_id": "vm113-news-ru-storage-policy", "sequence": 20, "renewal_sequence": 20, "renewal_sha256": hash(r), "mandate_sha256": mh, "issued_at": at(-10*time.Hour - 40*time.Minute), "expires_at": at(20 * time.Minute), "pins": doc{"policy": hash(policy), "backup": hash(a), "restore": hash(z), "plan": hash(plan), "tables": hash(nil), "readiness": hash(nil)}}, v, "news-storage-verifier")
	evidence := raw(doc{"cycle-pins": enc(old), "backup": enc(a), "restore": enc(z), "renewal": enc(r)})
	write("/scratch/evidence", evidence)
	write("/previous/cycle-pins.json", old)
	prev, trust, _, e := renewal.ReadEvidence(evidence, policy, hash(policy), pub(v), now)
	if e != nil {
		t.Fatal(e)
	}
	a, z, comps := receipts(cp, -5*time.Minute)
	roster := []doc{{"project": "news", "service": "rss", "container_id": "test", "image_id": "image", "network_mode": "internal"}}
	facts := doc{"component_id": "db"}
	start, end := at(-7*time.Minute), at(-6*time.Minute)
	capture := raw(doc{"schema": "storage-checkpoint-capture-evidence-v2", "state": "captured_unsigned", "capture_authorization": "caller_supplied_unverified", "boundary_signature": "absent", "owner_generation_evidence": "absent", "instance_id": instance, "profile": "news", "checkpoint_id": cp, "fence_id": "fence-" + cp, "approved_component_ids": ids, "approved_component_set_sha256": hash(raw(ids)), "writer_roster": roster, "capture_interval": doc{"opened_at": start, "closed_at": end}, "captures": []doc{{"component_id": "db", "started_at": start, "finished_at": end, "facts": doc{"facts": facts, "facts_sha256": hash(raw(facts))}}}, "quiescence_checks": []doc{{"component_id": "db", "phase": "before", "checked_at": start}, {"component_id": "db", "phase": "after", "checked_at": end}}})
	docs := map[string][]byte{"backup": a, "restore": z, "policy": policy, "capture": capture, "capture_plan": raw(doc{}), "roster": raw(roster), "deployment": raw(doc{"vmid": 113, "writers": roster}), "source_runtime": raw(doc{"binding": doc{"vmid": 113}}), "restored_runtime": raw(doc{"scope": "isolated_no_sender", "components": comps, "proof": doc{"previous": hash(r), "capture": hash(capture), "backup": hash(a), "restore": hash(z)}})}
	hashes := doc{}
	for k, d := range docs {
		hashes[k] = hash(d)
	}
	transfer := raw(doc{"checkpoint": cp, "previous": hash(r), "sequence": 20, "sha256": hashes})
	write("/scratch/transfer.json", transfer)
	archive, e := os.Open("/archive")
	if e != nil {
		t.Fatal(e)
	}
	defer archive.Close()
	p := renewal.Preparation{Previous: prev, Trust: trust, Head: state().Head, Archive: "test", Floor: 3, Generation: pub(g), Now: now, Issued: now}
	inputs, e := p.PrepareMounted(archive, docs, transfer, func(msg []byte) ([]byte, error) { return ed25519.Sign(v, msg), nil })
	if e != nil {
		t.Fatal(e)
	}
	if e = p.Store("/inputs", inputs); e != nil {
		t.Fatal(e)
	}
	t.Setenv("JOB_SHA256", hash(inputs["authority-job"]))
	stdin := os.Stdin
	defer func() { os.Stdin = stdin }()
	var saved []byte
	for i := 0; i < 2; i++ {
		f, e := os.Open("/scratch/evidence")
		if e != nil {
			t.Fatal(e)
		}
		os.Stdin = f
		e = completeAt("/scratch/transfer.json")
		f.Close()
		if e != nil {
			t.Fatal(i, e)
		}
		pins, e := os.ReadFile("/out/cycle-pins.json")
		if e != nil || state().Last != 4 || state().Pending != 0 || i > 0 && !bytes.Equal(pins, saved) {
			t.Fatal("restart", i, e)
		}
		saved = pins
	}
}
