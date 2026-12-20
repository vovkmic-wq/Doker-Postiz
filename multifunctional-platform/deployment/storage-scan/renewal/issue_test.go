package renewal

import (
	"bytes"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/hex"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestSeal(t *testing.T) {
	owner, sk, _ := ed25519.GenerateKey(nil)
	verifier, vk, _ := ed25519.GenerateKey(nil)
	sign := func(d document, k ed25519.PrivateKey, id string) []byte {
		d["signature"] = document{"algorithm": "Ed25519", "key_id": id, "value": base64.StdEncoding.EncodeToString(ed25519.Sign(k, canonical(d)))}
		return canonical(d)
	}
	now := time.Date(2026, 12, 20, 19, 0, 0, 123400000, time.UTC)
	rules := document{"profile": "news", "instance_id": instance, "publication_authority": false, "observer_image_digest": "sha256:" + digest(nil), "allowed_operations": []string{"new_collection", "new_preparation", "new_send"}, "backup_max_age_seconds": 86400, "restore_max_age_seconds": 604800, "metric_max_age_seconds": 180, "volumes": []string{"data"}, "data_classes": []string{"news"}}
	m := document{"schema": "news-storage-mandate-v1", "instance_id": instance, "interval_seconds": 39600, "components": []string{"db"}, "rules": rules, "verifier_sha256": digest(verifier)}
	mh := digest(sign(m, sk, "news-storage-owner"))
	y := document{"schema": "storage-policy-v4", "mode": "runtime", "continuity_mode": "verified_news_renewals", "synthetic_only": false, "owner_public_key_hex": hex.EncodeToString(owner), "mandate": m}
	for k, v := range rules {
		y[k] = v
	}
	b := Bundle{Policy: sign(y, sk, "vm113-news-ru-storage-policy")}
	makeDoc := func(schema, state string) document {
		return document{"schema": schema, "profile": "news", "instance_id": instance, "state": state, "checkpoint_id": "news-vm113-000000000000", "verified_at": now.Add(-time.Hour)}
	}
	a := makeDoc("storage-backup-receipt-v1", "verified")
	a["components"] = []document{{"component_id": "db", "byte_length": 285012504, "source_fingerprint_sha256": digest(nil)}}
	b.Backup = canonical(a)
	z := makeDoc("storage-restore-receipt-v1", "passed")
	z["isolated"] = true
	z["paused"] = true
	z["backup_receipt_sha256"] = digest(b.Backup)
	z["components"] = []document{{"component_id": "db", "restored_fingerprint_sha256": digest(nil)}}
	b.Restore = canonical(z)
	prev := Transition{Current: Trust{owner, verifier, 20, digest(nil)}, RenewalSequence: 20, RenewalHash: digest(nil), Policy: digest(b.Policy), Tables: digest(nil), Plan: digest(nil), Readiness: digest(nil), Boundary: digest(nil), Project: "news", PolicyKeyID: "vm113-news-ru-storage-policy", LastBackup: now.Add(-9 * time.Hour)}
	b.Renewal = sign(document{"schema": "news-storage-renewal-v1", "sequence": 21, "previous_sha256": prev.RenewalHash, "mandate_sha256": mh, "backup_sha256": digest(b.Backup), "restore_sha256": digest(b.Restore)}, vk, "news-storage-verifier")
	calls := 0
	stampIt := func(raw []byte) ([]byte, error) { calls++; return ed25519.Sign(vk, raw), nil }
	raw, err := sealManifest(b, prev, now, stampIt)
	if err != nil || decode(raw)["issued_at"] != "2026-12-20T19:00:00.123400Z" || decode(raw)["expires_at"] != "2026-12-21T06:00:00.123400Z" {
		t.Fatal(err)
	}
	for i := 0; i < 6; i++ {
		x, p := b, prev
		switch i {
		case 0:
			x.Manifest = raw
		case 1:
			x.Restore = nil
		case 2:
			p.RenewalHash = digest(raw)
		case 3:
			p.PolicyExpires = now
		case 4:
			p.Current.Verifier = owner
		case 5:
			p.LastBackup = now
		}
		if _, err := sealManifest(x, p, now, stampIt); err == nil || calls != 1 {
			t.Fatal(i, err, calls)
		}
	}
	if _, err := sealManifest(b, prev, now, func(raw []byte) ([]byte, error) { return ed25519.Sign(sk, raw), nil }); err == nil {
		t.Fatal("wrong signer")
	}
}

func TestHistoricalManifest(t *testing.T) {
	path := os.Getenv("NEWS_TEST_VERIFIED_ARCHIVE")
	prior := os.Getenv("NEWS_TEST_PREVIOUS_MANIFEST")
	pub := os.Getenv("NEWS_TEST_VERIFIER_PUBLIC")
	if path == "" || prior == "" || pub == "" {
		t.Skip("requires retained signed predecessor and public verifier")
	}
	read := func(p string) []byte {
		v, e := os.ReadFile(p)
		if e != nil {
			t.Fatal(e)
		}
		return v
	}
	get := func(k string) []byte { return read(filepath.Join(path, "final", k+".json")) }
	b := Bundle{Policy: read(filepath.Join(path, "documents/policy.json")), Backup: get("backup"), Restore: get("restore"), Renewal: get("renewal")}
	owner, _ := hex.DecodeString(decode(b.Policy)["owner_public_key_hex"].(string))
	verifier, err := base64.StdEncoding.DecodeString(pub)
	if err != nil {
		t.Fatal(err)
	}
	old := read(prior)
	p := decode(old)
	pins := object(p["pins"])
	if !signed(p, verifier, "news-storage-verifier") {
		t.Fatal("prior signature")
	}
	prev := Transition{Current: Trust{owner, verifier, number(p["sequence"]), digest(old)}, RenewalSequence: number(p["renewal_sequence"]), RenewalHash: p["renewal_sha256"].(string), Policy: pins["policy"].(string), Tables: pins["tables"].(string), Readiness: pins["readiness"].(string), Plan: digest(get("plan")), Boundary: digest(get("boundary")), Project: p["project"].(string), PolicyKeyID: p["policy_key_id"].(string), LastBackup: stamp(decode(read(filepath.Join(filepath.Dir(prior), "backup.json")))["verified_at"])}
	original := get("cycle-pins")
	if os.Getenv("NEWS_TEST_OWNER_GENERATION_PUBLIC") != "" {
		pubKey := func(name string) ed25519.PublicKey {
			key, err := base64.StdEncoding.DecodeString(os.Getenv(name))
			if err != nil {
				t.Fatal(err)
			}
			return key
		}
		proof := AuthorityProof{
			Job:             read(filepath.Join(path, "inputs/authority-job.json")),
			Pair:            read(filepath.Join(path, "issued/owner_pair.json")),
			Boundary:        read(filepath.Join(path, "issued/boundary.json")),
			Issuance:        read(filepath.Join(path, "issued/issuance.json")),
			OwnerGeneration: pubKey("NEWS_TEST_OWNER_GENERATION_PUBLIC"),
			BoundaryKey:     pubKey("NEWS_TEST_BOUNDARY_PUBLIC"),
			Floor:           33,
		}
		files := map[string][]byte{}
		for _, k := range append(append([]string{}, required...), "owner_lock", "request", "renewal") {
			files[k] = read(filepath.Join(path, "inputs", k+".json"))
		}
		job := decode(proof.Job)
		previousFile := func(k string) []byte { return read(filepath.Join(filepath.Dir(prior), k+".json")) }
		previous := Bundle{Manifest: old, Policy: b.Policy, Backup: previousFile("backup"), Restore: previousFile("restore"), Renewal: previousFile("renewal")}
		rx := Receiver{previous, prev.Current, previousFile("plan"), proof.OwnerGeneration, proof.BoundaryKey, b.Backup, b.Restore}
		wire := document{}
		for _, k := range stageNames {
			wire[k] = base64.StdEncoding.EncodeToString(get(k))
		}
		at := stamp(decode(original)["issued_at"])
		currentSet, err := decodeStage(canonical(wire))
		if err != nil {
			t.Fatal(err)
		}
		currentRX := rx
		currentRX.Previous = Bundle{original, b.Renewal, b.Policy, b.Backup, b.Restore}
		currentRX.Trust.Sequence++
		currentRX.Trust.ManifestHash = digest(original)
		currentRX.PriorPlan = get("plan")
		if err := currentRX.ValidateCurrent(currentSet, at); err != nil {
			t.Fatal("installed", err)
		}
		if _, e := rx.Check(canonical(wire), at.Add(-time.Microsecond)); e == nil {
			t.Fatal("accepted before issue")
		}
		expires := stamp(decode(original)["expires_at"])
		if _, e := rx.Check(canonical(wire), expires.Add(-time.Microsecond)); e != nil {
			t.Fatal("valid until expiry", e)
		}
		if _, e := rx.Check(canonical(wire), expires); e == nil {
			t.Fatal("accepted at expiry")
		}
		if _, e := rx.Check(canonical(wire), at); e != nil {
			t.Fatal("receiver", e)
		}
		for _, k := range stageNames {
			saved := wire[k]
			wire[k] = base64.StdEncoding.EncodeToString(previousFile(k))
			if _, e := rx.Check(canonical(wire), at); e == nil {
				t.Fatal("mixed generation accepted", k)
			}
			wire[k] = saved
		}
		t.Log("receiver accepted successor and rejected nine mixed generations")
		prep := Preparation{Previous: previous, Trust: prev.Current, Head: job["ledger_head"].(string), Archive: job["archive_uuid"].(string), Floor: 31, Generation: proof.OwnerGeneration, Issued: stamp(job["issued_at"]), Now: stamp(job["issued_at"])}
		root, openErr := os.Open(path)
		if openErr != nil {
			t.Fatal(openErr)
		}
		defer root.Close()
		docs := map[string][]byte{}
		for _, k := range required {
			docs[k] = read(filepath.Join(path, "documents", k+".json"))
		}
		replayRenewal := func(msg []byte) ([]byte, error) {
			d := decode(b.Renewal)
			s := object(d["signature"])["value"].(string)
			delete(d, "signature")
			if !bytes.Equal(msg, canonical(d)) {
				t.Fatal("renewal differs")
			}
			return base64.StdEncoding.DecodeString(s)
		}
		transfer := read(filepath.Join(path, "transfer.json"))
		prepared, prepErr := prep.Prepare(root, docs, transfer, replayRenewal)
		if prepErr != nil {
			t.Fatal("prepare", prepErr)
		}
		if len(prepared) != 13 || !bytes.Equal(prepared["authority-job"], proof.Job) {
			t.Fatal("job differs")
		}
		for k, v := range files {
			if !bytes.Equal(prepared[k], v) {
				t.Fatal("prepared input differs", k)
			}
		}
		t.Log("13 preparation documents match")
		if os.Getenv("NEWS_TEST_MOUNTED") == "1" {
			archive, e := os.Open("/archive")
			if e != nil {
				t.Fatal(e)
			}
			defer archive.Close()
			mounted, e := prep.PrepareMounted(archive, docs, transfer, replayRenewal)
			if e != nil || !bytes.Equal(mounted["authority-job"], proof.Job) {
				t.Fatal("mounted archive", e)
			}
			t.Log("read-only signer mount matched")
		}
		parsedTransfer, errParse := bridge(transfer)
		if errParse != nil {
			t.Fatal(errParse)
		}
		compact := canonical(parsedTransfer)
		again, errCompact := prep.Prepare(root, docs, compact, replayRenewal)
		if errCompact != nil || !bytes.Equal(again["authority-job"], proof.Job) {
			t.Fatal("compact transfer", errCompact)
		}
		for _, invalid := range [][]byte{append([]byte(`{"sequence":19,`), compact[1:]...), append(bytes.Clone(compact), '0')} {
			if _, err := prep.Prepare(root, docs, invalid, func([]byte) ([]byte, error) { t.Fatal("invalid transfer signed"); return nil, nil }); err == nil {
				t.Fatal("invalid transfer accepted")
			}
		}
		t.Log("both transfer encodings match, duplicate and trailing data rejected")
		for _, mode := range []string{"wrong_vm", "foreign_restore", "early", "expired", "wrong_archive", "old_manifest", "bad_roster", "wrong_pin", "late_capture"} {
			alt := prep
			inputs := map[string][]byte{}
			for k, v := range docs {
				inputs[k] = v
			}
			switch mode {
			case "late_capture":
				d := decode(inputs["capture"])
				late := utcStamp(stamp(decode(inputs["backup"])["verified_at"]).Add(time.Microsecond))
				rows, checks := list(d["captures"]), list(d["quiescence_checks"])
				object(rows[len(rows)-1])["finished_at"] = late
				object(checks[len(checks)-1])["checked_at"] = late
				object(d["capture_interval"])["closed_at"] = late
				inputs["capture"] = canonical(d)
				proof := decode(inputs["restored_runtime"])
				object(proof["proof"])["capture"] = digest(inputs["capture"])
				inputs["restored_runtime"] = canonical(proof)
			case "wrong_vm":
				d := decode(inputs["deployment"])
				d["vmid"] = 112
				inputs["deployment"] = canonical(d)
			case "foreign_restore":
				d := decode(inputs["restored_runtime"])
				object(d["proof"])["previous"] = digest(nil)
				inputs["restored_runtime"] = canonical(d)
			case "early":
				w, e := Inspect(previous, prev.Current, prep.Now)
				if e != nil {
					t.Fatal(e)
				}
				d := decode(inputs["backup"])
				d["verified_at"] = utcStamp(w.Start.Add(-time.Microsecond))
				inputs["backup"] = canonical(d)
			case "expired":
				alt.Now = alt.Now.Add(24 * time.Hour)
			case "wrong_archive":
				alt.Archive = "other"
			case "old_manifest":
				alt.Trust.Sequence--
			case "bad_roster":
				inputs["roster"] = []byte("[]")
			}
			hashes := map[string]string{}
			for k, v := range inputs {
				hashes[k] = digest(v)
			}
			if mode == "wrong_pin" {
				hashes["capture"] = digest(nil)
			}
			tr, e := bridge(transfer)
			if e != nil {
				t.Fatal(e)
			}
			tr["sha256"] = hashes
			if _, err := alt.Prepare(root, inputs, canonical(tr), func([]byte) ([]byte, error) { t.Fatal("unexpected signing", mode); return nil, nil }); err == nil {
				t.Fatal("accepted", mode)
			}
		}
		t.Log("9 invalid preparations refused before signing")
		mandate := object(decode(files["policy"])["mandate"])
		cp := decode(files["backup"])["checkpoint_id"].(string)
		if _, err := inspectCapture(files["capture"], files["roster"], cp, mandate); err != nil {
			t.Fatal(err)
		}
		check := func() error {
			return CheckJob(proof.Job, digest(proof.Job), job["ledger_head"].(string), job["archive_uuid"].(string), 31, prev, stamp(job["issued_at"]), files, proof.OwnerGeneration)
		}
		if err := check(); err != nil {
			t.Fatal(err)
		}
		for k, original := range files {
			files[k] = nil
			if check() == nil {
				t.Fatal("missing input", k)
			}
			files[k] = original
		}
		// A self-consistent request for a different restoration must not
		// reserve the approved generation, even with an updated job pin.
		originalJob, originalRequest := proof.Job, files["request"]
		req := decode(originalRequest)
		other := append([]byte(nil), files["restore"]...)
		other = append(other, '\n')
		req["restore_receipt_b64"] = base64.StdEncoding.EncodeToString(other)
		object(req["restored_payload_template"])["restore_receipt_sha256"] = digest(other)
		files["request"] = canonical(req)
		object(job["approved_hashes"])["request"] = digest(files["request"])
		proof.Job = canonical(job)
		if check() == nil {
			t.Fatal("unbound restore receipt accepted")
		}
		proof.Job, files["request"] = originalJob, originalRequest
		calls := 0
		replay := func(msg []byte) ([]byte, error) {
			if calls >= 2 {
				t.Fatal("extra signature")
			}
			d := decode([][]byte{proof.Boundary, proof.Issuance}[calls])
			s := object(d["signature"])["value"].(string)
			delete(d, "signature")
			if !bytes.Equal(msg, canonical(d)) {
				t.Fatal("boundary payload mismatch", calls)
			}
			calls++
			return base64.StdEncoding.DecodeString(s)
		}
		got, err := SealBoundary(proof.Job, digest(proof.Job), job["ledger_head"].(string), job["archive_uuid"].(string), 31, prev, stamp(job["issued_at"]), files, proof.Pair, proof.OwnerGeneration, proof.BoundaryKey, replay)
		if err != nil || calls != 2 || !bytes.Equal(got.Boundary, proof.Boundary) || !bytes.Equal(got.Issuance, proof.Issuance) {
			t.Fatal("boundary replay", calls, err)
		}
		t.Log("both boundary documents match")
		if os.Getenv("NEWS_TEST_MOUNTED") == "1" {
			archive, e := os.Open("/archive")
			if e != nil {
				t.Fatal(e)
			}
			defer archive.Close()
			calls = 0
			commits := 0
			commit := func(body []byte, pin string) ([]byte, error) {
				if !bytes.Equal(body, files["request"]) || pin != digest(files["request"]) {
					t.Fatal("commit differs")
				}
				commits++
				return proof.Pair, nil
			}
			prep.Floor = 0
			reissued, e := prep.IssueMounted(archive, prepared, transfer, digest(proof.Job), proof.BoundaryKey, commit, replay)
			if e != nil || calls != 2 || commits != 1 || !bytes.Equal(reissued.Issuance, proof.Issuance) {
				t.Fatal("issue mounted", e)
			}
			prepared["renewal"] = append(bytes.Clone(b.Renewal), ' ')
			if _, e := prep.IssueMounted(archive, prepared, transfer, digest(proof.Job), proof.BoundaryKey, commit, replay); e == nil || commits != 1 || calls != 2 {
				t.Fatal("invalid renewal reached ledger")
			}
			t.Log("mounted issue matched, bad renewal rejected before ledger")
			prepared["renewal"] = b.Renewal
			prep.Now = stamp(decode(original)["issued_at"])
			finalCalls := 0
			pinsReplay := func(body []byte) ([]byte, error) {
				finalCalls++
				d := decode(original)
				sig := object(d["signature"])["value"].(string)
				delete(d, "signature")
				if !bytes.Equal(canonical(d), body) {
					t.Fatal("pins payload mismatch")
				}
				return base64.StdEncoding.DecodeString(sig)
			}
			for _, saved := range [][]byte{nil, original} {
				final, e := prep.FinalMounted(archive, prepared, transfer, previousFile("plan"), proof, saved, pinsReplay)
				if e != nil || len(final) != 9 || finalCalls != 1 {
					t.Fatal("final", e, finalCalls)
				}
				for name, v := range final {
					if !bytes.Equal(v, read(filepath.Join(path, "final", name))) {
						t.Fatal("final file differs", name)
					}
				}
			}
			t.Log("9 final documents matched, no second signing on restart")
		}
		if err := proof.Check(b, prev); err != nil {
			t.Fatal(err)
		}
		for i := 0; i < 5; i++ {
			x := proof
			switch i {
			case 0:
				x.Floor--
			case 1:
				x.OwnerGeneration = verifier
			case 2:
				x.Boundary = x.Job
			case 3:
				x.Issuance = x.Pair
			case 4:
				x.Pair = nil
			}
			if x.Check(b, prev) == nil {
				t.Fatal("invalid proof accepted", i)
			}
		}
		t.Log("authority receipts verified")
	}
	expected := decode(original)
	got, err := sealManifest(b, prev, stamp(expected["issued_at"]), func(raw []byte) ([]byte, error) {
		// Reuse only the saved signature for exactly the original unsigned bytes.
		sig := object(expected["signature"])
		delete(expected, "signature")
		if !bytes.Equal(raw, canonical(expected)) {
			t.Fatal("unsigned bytes differ")
		}
		return base64.StdEncoding.DecodeString(sig["value"].(string))
	})
	if err != nil || !bytes.Equal(got, original) {
		t.Fatal("manifest mismatch", err)
	}
	t.Log("byte-identical historical manifest", len(got))
}
