package renewal

import (
	"bytes"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"time"
)

// Python's isoformat preserves six digits when a fractional second is present.
func utcStamp(t time.Time) string {
	if t.Nanosecond() == 0 {
		return t.UTC().Format(time.RFC3339)
	}
	return t.UTC().Format("2006-01-02T15:04:05.000000Z")
}

var invalidIssue = errors.New("RENEWAL_ISSUE_INVALID")

// buildManifest derives the unsigned bytes only. Boundary and plan must be
// pinned independently by the coordinated recovery verifier.
func buildManifest(b Bundle, expected Transition, clock time.Time) (document, error) {
	now := clock.UTC().Truncate(time.Microsecond)
	t := expected.Current
	y, r, a, z := decode(b.Policy), decode(b.Renewal), decode(b.Backup), decode(b.Restore)
	m := object(y["mandate"])
	rules := object(m["rules"])
	if !signed(y, t.Owner, "vm113-news-ru-storage-policy") || !signed(m, t.Owner, "news-storage-owner") ||
		!signed(r, t.Verifier, "news-storage-verifier") || bytes.Equal(t.Owner, t.Verifier) ||
		y["owner_public_key_hex"] != hex.EncodeToString(t.Owner) || m["verifier_sha256"] != digest(t.Verifier) ||
		y["schema"] != "storage-policy-v4" || y["mode"] != "runtime" || y["synthetic_only"] != false || y["continuity_mode"] != "verified_news_renewals" ||
		m["schema"] != "news-storage-mandate-v1" || m["instance_id"] != instance ||
		r["schema"] != "news-storage-renewal-v1" || len(r) != 7 || r["mandate_sha256"] != digest(canonical(m)) ||
		r["previous_sha256"] != expected.RenewalHash || number(r["sequence"]) != expected.RenewalSequence+1 ||
		r["backup_sha256"] != digest(b.Backup) || r["restore_sha256"] != digest(b.Restore) || digest(b.Policy) != expected.Policy ||
		t.Sequence <= 0 || t.Sequence >= 1<<62 || expected.RenewalSequence <= 0 || expected.Project == "" || expected.PolicyKeyID != "vm113-news-ru-storage-policy" ||
		rules["publication_authority"] != false || !validPin.MatchString(srcDigest(rules["observer_image_digest"])) ||
		!bytes.Equal(canonical(rules["allowed_operations"]), canonical([]string{"new_collection", "new_preparation", "new_send"})) {
		return nil, invalidIssue
	}
	for _, h := range []string{expected.RenewalHash, t.ManifestHash, expected.Tables, expected.Plan, expected.Readiness, expected.Boundary} {
		if !validPin.MatchString(h) {
			return nil, invalidIssue
		}
	}
	for _, d := range []document{a, z, rules, y} {
		if d["instance_id"] != instance || d["profile"] != "news" {
			return nil, invalidIssue
		}
	}
	for _, k := range []string{"allowed_operations", "backup_max_age_seconds", "restore_max_age_seconds", "metric_max_age_seconds", "data_classes", "volumes"} {
		if rules[k] == nil || !bytes.Equal(canonical(rules[k]), canonical(y[k])) {
			return nil, invalidIssue
		}
	}
	cp, _ := a["checkpoint_id"].(string)
	if !checkpointName.MatchString(cp) || z["checkpoint_id"] != cp || z["backup_receipt_sha256"] != digest(b.Backup) || a["state"] != "verified" ||
		a["schema"] != "storage-backup-receipt-v1" || z["schema"] != "storage-restore-receipt-v1" || z["state"] != "passed" || z["isolated"] != true || z["paused"] != true {
		return nil, invalidIssue
	}
	if _, err := components(list(m["components"]), list(a["components"]), list(z["components"])); err != nil {
		return nil, err
	}
	interval := number(m["interval_seconds"])
	ttl := interval
	if _, ok := m["delegation_ttl_seconds"]; ok {
		ttl = number(m["delegation_ttl_seconds"])
		if len(m) != 8 {
			return nil, invalidIssue
		}
	} else if len(m) != 7 {
		return nil, invalidIssue
	}
	ba, ra := number(rules["backup_max_age_seconds"]), number(rules["restore_max_age_seconds"])
	if interval <= 0 || ttl < interval || ttl > min(ba, ra) || interval >= min(ba, ra) || max(ba, ra) > int64((1<<63-1)/time.Second) {
		return nil, invalidIssue
	}
	backup, restore := stamp(a["verified_at"]), stamp(z["verified_at"])
	add := func(t time.Time, n int64) time.Time { return t.Add(time.Duration(n) * time.Second) }
	if expected.LastBackup.IsZero() || !backup.After(expected.LastBackup) || restore.Before(backup) || restore.After(now) || !now.Before(add(backup, interval)) {
		return nil, invalidIssue
	}
	expires := add(now, ttl)
	for _, limit := range []time.Time{add(backup, ba), add(restore, ra), expected.PolicyExpires} {
		if !limit.IsZero() && limit.Before(expires) {
			expires = limit
		}
	}
	if !now.Before(expires.Truncate(time.Microsecond)) {
		return nil, invalidIssue
	}
	pins := document{"policy": expected.Policy, "tables": expected.Tables, "readiness": expected.Readiness, "plan": expected.Plan, "boundary": expected.Boundary, "backup": digest(b.Backup), "restore": digest(b.Restore)}
	return document{"schema": "storage-cycle-pins-v3", "instance_id": instance, "profile": "news", "project": expected.Project, "image_digest": rules["observer_image_digest"], "policy_key_id": expected.PolicyKeyID, "sequence": t.Sequence + 1, "previous_manifest_sha256": t.ManifestHash, "renewal_sequence": expected.RenewalSequence + 1, "renewal_sha256": digest(b.Renewal), "mandate_sha256": digest(canonical(m)), "pins": pins, "issued_at": utcStamp(now), "expires_at": utcStamp(expires)}, nil
}

// Seal only after the external verifier has accepted the exact archive and
// the issuer holds the ledger fence. Existing signed bytes are never replaced.
func sealManifest(b Bundle, expected Transition, now time.Time, sign func([]byte) ([]byte, error)) ([]byte, error) {
	if len(b.Manifest) != 0 {
		return nil, invalidIssue
	}
	doc, err := buildManifest(b, expected, now)
	if err != nil {
		return nil, err
	}
	raw := canonical(doc)
	sig, err := sign(bytes.Clone(raw))
	if err != nil {
		return nil, err
	}
	if !ed25519.Verify(expected.Current.Verifier, raw, sig) {
		return nil, invalidIssue
	}
	doc["signature"] = document{"algorithm": "Ed25519", "key_id": "news-storage-verifier", "value": base64.StdEncoding.EncodeToString(sig)}
	b.Manifest = canonical(doc)
	if _, err := InspectSuccessor(b, expected, now); err != nil {
		return nil, err
	}
	return b.Manifest, nil
}
