package renewal

import (
	"crypto/ed25519"
	"encoding/base64"
	"testing"
	"time"
)

func TestJobBindsRestore(t *testing.T) {
	key := ed25519.NewKeyFromSeed(make([]byte, 32)).Public().(ed25519.PublicKey)
	files := map[string][]byte{"renewal": []byte("{}")}
	cp := "news-vm113-123456abcdef"
	pins := map[string]string{}
	for _, k := range required {
		files[k] = canonical(document{"checkpoint_id": cp, "name": k})
	}
	d, m := sampleCapture(cp)
	files["policy"] = canonical(document{"mandate": m})
	files["capture"] = canonical(d)
	files["roster"] = canonical(d["writer_roster"])
	for _, k := range required {
		pins[k] = digest(files[k])
	}
	head := digest([]byte("head"))
	lock, request, err := GenerationInputs(pins, cp, head, 31, files["restore"], key)
	if err != nil {
		t.Fatal(err)
	}
	files["owner_lock"], files["request"] = lock, request
	now := time.Unix(1797789000, 0).UTC()
	prev := Transition{RenewalSequence: 19, RenewalHash: digest([]byte("prior"))}
	check := func() error {
		hashes := document{}
		for k, v := range files {
			if k != "renewal" {
				hashes[k] = digest(v)
			}
		}
		job := canonical(document{"schema": "news-omv-checkpoint-job-v1", "instance_id": instance, "publication_authority": false, "approved_hashes": hashes, "renewal_sha256": digest(files["renewal"]), "previous_renewal_sequence": 19, "previous_renewal_sha256": prev.RenewalHash, "sequence_floor": 31, "archive_uuid": "test", "ledger_head": head, "issued_at": now.Format(time.RFC3339)})
		return CheckJob(job, digest(job), head, "test", 31, prev, now, files, key)
	}
	if err := check(); err != nil {
		t.Fatal(err)
	}
	r := decode(request)
	other := []byte("different")
	r["restore_receipt_b64"] = base64.StdEncoding.EncodeToString(other)
	object(r["restored_payload_template"])["restore_receipt_sha256"] = digest(other)
	files["request"] = canonical(r)
	if check() == nil {
		t.Fatal("different restoration accepted")
	}
}
