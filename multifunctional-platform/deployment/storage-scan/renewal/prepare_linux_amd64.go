package renewal

import (
	"bytes"
	"crypto/ed25519"
	"encoding/base64"
	"os"
	"time"
)

// Preparation uses the installed verifier and last accepted generation.
// Only the renewal is signed here. The ledger and boundary remain separate.
type Preparation struct {
	Previous      Bundle
	Trust         Trust
	Head, Archive string
	Floor         int64
	Generation    ed25519.PublicKey
	Issued, Now   time.Time
}

func (p Preparation) Prepare(root *os.File, docs map[string][]byte, transfer []byte, sign func([]byte) ([]byte, error)) (map[string][]byte, error) {
	return p.prepareAt(root, "archive", docs, transfer, sign)
}

func (p Preparation) PrepareMounted(root *os.File, docs map[string][]byte, transfer []byte, sign func([]byte) ([]byte, error)) (map[string][]byte, error) {
	return p.prepareAt(root, ".", docs, transfer, sign)
}

func (p Preparation) prepareAt(root *os.File, child string, docs map[string][]byte, transfer []byte, sign func([]byte) ([]byte, error)) (map[string][]byte, error) {
	if len(transfer) > 65536 {
		return nil, invalidIssue
	}
	// Historical Python transfers used spaced JSON. Reject duplicate keys
	// and trailing data before comparing the authenticated document hashes.
	tr, parseErr := bridge(transfer)
	if parseErr != nil || len(tr) != 4 || number(tr["sequence"]) != p.Trust.Sequence || tr["previous"] != digest(p.Previous.Renewal) {
		return nil, invalidIssue
	}
	pins := object(tr["sha256"])
	if root == nil || sign == nil || len(docs) != len(required) || len(pins) != len(required) || p.Issued.After(p.Now) || p.Issued.IsZero() || p.Archive == "" || bytes.Equal(p.Generation, p.Trust.Owner) || bytes.Equal(p.Generation, p.Trust.Verifier) {
		return nil, invalidIssue
	}
	out := map[string][]byte{}
	hashes := map[string]string{}
	for _, k := range required {
		if len(docs[k]) == 0 || len(docs[k]) > 16<<20 || digest(docs[k]) != pins[k] {
			return nil, invalidIssue
		}
		out[k] = bytes.Clone(docs[k])
		hashes[k] = digest(out[k])
	}
	window, err := Inspect(p.Previous, p.Trust, p.Now)
	if err != nil {
		return nil, err
	}
	old := decode(p.Previous.Manifest)
	oldBackup := decode(p.Previous.Backup)
	oldRestore := decode(p.Previous.Restore)
	m := object(decode(out["policy"])["mandate"])
	rules := object(m["rules"])
	prev := Transition{Current: p.Trust, RenewalSequence: number(old["renewal_sequence"]), RenewalHash: digest(p.Previous.Renewal)}
	if !bytes.Equal(out["policy"], p.Previous.Policy) || rules["publication_authority"] != false || rules["archive_uuid"] != p.Archive || prev.RenewalSequence >= 1<<62 {
		return nil, invalidIssue
	}
	a, z := decode(out["backup"]), decode(out["restore"])
	cp, _ := a["checkpoint_id"].(string)
	if tr["checkpoint"] != cp {
		return nil, invalidIssue
	}
	start, end := stamp(a["verified_at"]), stamp(z["verified_at"])
	interval := number(m["interval_seconds"])
	if !checkpointName.MatchString(cp) || cp == oldBackup["checkpoint_id"] || start.Before(window.Start) || start.Before(stamp(old["issued_at"])) ||
		!start.After(stamp(oldBackup["verified_at"])) || !end.After(stamp(oldRestore["verified_at"])) || end.Before(start) || end.After(p.Issued) ||
		interval <= 0 || interval >= min(number(rules["backup_max_age_seconds"]), number(rules["restore_max_age_seconds"])) || !p.Now.Before(start.Add(time.Duration(interval)*time.Second)) {
		return nil, invalidIssue
	}
	restored := decode(out["restored_runtime"])
	proof := object(restored["proof"])
	deployment := decode(out["deployment"])
	if restored["scope"] != "isolated_no_sender" || !bytes.Equal(canonical(restored["components"]), canonical(z["components"])) ||
		proof["previous"] != prev.RenewalHash || proof["backup"] != hashes["backup"] || proof["restore"] != hashes["restore"] || proof["capture"] != hashes["capture"] ||
		number(deployment["vmid"]) != 113 || !bytes.Equal(canonical(deployment["writers"]), out["roster"]) || number(object(decode(out["source_runtime"])["binding"])["vmid"]) != 113 {
		return nil, invalidIssue
	}
	capture, err := inspectCapture(out["capture"], out["roster"], cp, m)
	if err != nil {
		return nil, err
	}
	if stamp(capture.closed).After(start) {
		return nil, badCapture
	}
	if _, err := checkArchiveAt(root, child, cp, Bundle{Backup: out["backup"], Restore: out["restore"], Policy: out["policy"]}, [3]string{hashes["backup"], hashes["restore"], hashes["policy"]}); err != nil {
		return nil, err
	}
	lock, req, err := GenerationInputs(hashes, cp, p.Head, p.Floor, out["restore"], p.Generation)
	if err != nil {
		return nil, err
	}
	if _, err := Reservation(req, digest(req), p.Generation); err != nil {
		return nil, err
	}
	out["owner_lock"], out["request"] = lock, req
	hashes["owner_lock"], hashes["request"] = digest(lock), digest(req)
	renewal := document{"schema": "news-storage-renewal-v1", "sequence": prev.RenewalSequence + 1, "previous_sha256": prev.RenewalHash, "mandate_sha256": digest(canonical(m)), "backup_sha256": hashes["backup"], "restore_sha256": hashes["restore"]}
	raw := canonical(renewal)
	sig, err := sign(bytes.Clone(raw))
	if err != nil {
		return nil, err
	}
	if !ed25519.Verify(p.Trust.Verifier, raw, sig) {
		return nil, invalidIssue
	}
	renewal["signature"] = document{"algorithm": "Ed25519", "key_id": "news-storage-verifier", "value": base64.StdEncoding.EncodeToString(sig)}
	out["renewal"] = canonical(renewal)
	job := canonical(document{"schema": "news-omv-checkpoint-job-v1", "instance_id": instance, "publication_authority": false, "approved_hashes": hashes, "renewal_sha256": digest(out["renewal"]), "previous_renewal_sequence": prev.RenewalSequence, "previous_renewal_sha256": prev.RenewalHash, "sequence_floor": p.Floor, "archive_uuid": p.Archive, "ledger_head": p.Head, "issued_at": utcStamp(p.Issued)})
	if err := CheckJob(job, digest(job), p.Head, p.Archive, p.Floor, prev, p.Now, out, p.Generation); err != nil {
		return nil, err
	}
	out["authority-job"] = job
	return out, nil
}
