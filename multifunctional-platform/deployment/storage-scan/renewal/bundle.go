package renewal

import (
	"bytes"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"strconv"
	"time"
)

type document = map[string]any
type Bundle struct{ Manifest, Renewal, Policy, Backup, Restore []byte }
type Trust struct {
	Owner, Verifier ed25519.PublicKey
	Sequence        int64
	ManifestHash    string
}

func digest(b []byte) string { h := sha256.Sum256(b); return hex.EncodeToString(h[:]) }
func canonical(v any) []byte {
	var b bytes.Buffer
	enc := json.NewEncoder(&b)
	enc.SetEscapeHTML(false)
	if enc.Encode(v) != nil {
		return nil
	}
	return bytes.TrimSuffix(b.Bytes(), []byte("\n"))
}
func decode(raw []byte) document {
	var d document
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	if dec.Decode(&d) != nil || d == nil || !bytes.Equal(raw, canonical(d)) {
		return nil
	}
	return d
}
func signed(d document, key ed25519.PublicKey, id string) bool {
	s, _ := d["signature"].(document)
	if len(key) != ed25519.PublicKeySize || len(s) != 3 || s["key_id"] != id || s["algorithm"] != "Ed25519" {
		return false
	}
	text, _ := s["value"].(string)
	sig, err := base64.StdEncoding.Strict().DecodeString(text)
	if err != nil || base64.StdEncoding.EncodeToString(sig) != text {
		return false
	}
	body := document{}
	for k, v := range d {
		if k != "signature" {
			body[k] = v
		}
	}
	return ed25519.Verify(key, canonical(body), sig)
}
func object(x any) document { d, _ := x.(document); return d }
func list(x any) []any      { a, _ := x.([]any); return a }
func number(x any) int64 {
	n, _ := x.(json.Number)
	v, err := strconv.ParseInt(string(n), 10, 64)
	if err != nil {
		return 0
	}
	return v
}
func stamp(x any) time.Time { s, _ := x.(string); t, _ := time.Parse(time.RFC3339Nano, s); return t }

const instance = "news-ru-production-vm113"

// Check a previously accepted generation against independent trust inputs.
// This read-only comparison does not authorize a successor or verify archive bytes.
func Inspect(b Bundle, t Trust, now time.Time) (Window, error) {
	fail := func(code string) (Window, error) { return Window{}, errors.New(code) }
	p, r, y, a, z := decode(b.Manifest), decode(b.Renewal), decode(b.Policy), decode(b.Backup), decode(b.Restore)
	m := object(y["mandate"])
	rules := object(m["rules"])
	pins := object(p["pins"])
	if t.Sequence < 1 || digest(b.Manifest) != t.ManifestHash || number(p["sequence"]) != t.Sequence ||
		!signed(p, t.Verifier, "news-storage-verifier") || !signed(r, t.Verifier, "news-storage-verifier") ||
		!signed(y, t.Owner, "vm113-news-ru-storage-policy") || !signed(m, t.Owner, "news-storage-owner") ||
		bytes.Equal(t.Owner, t.Verifier) || m["verifier_sha256"] != digest(t.Verifier) || y["owner_public_key_hex"] != hex.EncodeToString(t.Owner) {
		return fail("RENEWAL_TRUST_INVALID")
	}
	if p["schema"] != "storage-cycle-pins-v3" || r["schema"] != "news-storage-renewal-v1" || y["schema"] != "storage-policy-v4" ||
		y["mode"] != "runtime" || y["synthetic_only"] != false || y["continuity_mode"] != "verified_news_renewals" ||
		m["schema"] != "news-storage-mandate-v1" || m["instance_id"] != instance ||
		a["schema"] != "storage-backup-receipt-v1" || z["schema"] != "storage-restore-receipt-v1" {
		return fail("RENEWAL_SCOPE_INVALID")
	}
	for _, d := range []document{p, y, a, z, rules} {
		if d["instance_id"] != instance || d["profile"] != "news" {
			return fail("RENEWAL_SCOPE_INVALID")
		}
	}
	for _, k := range []string{"allowed_operations", "backup_max_age_seconds", "restore_max_age_seconds", "metric_max_age_seconds", "data_classes", "volumes"} {
		if rules[k] == nil || !bytes.Equal(canonical(rules[k]), canonical(y[k])) {
			return fail("RENEWAL_POLICY_MISMATCH")
		}
	}
	if p["renewal_sha256"] != digest(b.Renewal) || number(p["renewal_sequence"]) < 1 || number(p["renewal_sequence"]) != number(r["sequence"]) ||
		p["mandate_sha256"] != digest(canonical(m)) || r["mandate_sha256"] != p["mandate_sha256"] ||
		pins["policy"] != digest(b.Policy) || pins["backup"] != digest(b.Backup) || pins["restore"] != digest(b.Restore) ||
		r["backup_sha256"] != pins["backup"] || r["restore_sha256"] != pins["restore"] || z["backup_receipt_sha256"] != pins["backup"] {
		return fail("RENEWAL_HASH_MISMATCH")
	}
	id, _ := a["checkpoint_id"].(string)
	if id == "" || z["checkpoint_id"] != id || a["state"] != "verified" || z["state"] != "passed" || z["isolated"] != true || z["paused"] != true {
		return fail("RENEWAL_PAIR_INVALID")
	}
	size, err := components(list(m["components"]), list(a["components"]), list(z["components"]))
	if err != nil {
		return Window{}, err
	}
	return Plan(Evidence{stamp(a["verified_at"]), stamp(z["verified_at"]), stamp(p["issued_at"]), stamp(p["expires_at"]), size, number(m["interval_seconds"]), number(rules["backup_max_age_seconds"]), number(rules["restore_max_age_seconds"])}, now)
}

func components(ids, backup, restore []any) (int64, error) {
	bad := errors.New("RENEWAL_COMPONENT_INVALID")
	if len(ids) == 0 || len(ids) != len(backup) || len(ids) != len(restore) {
		return 0, bad
	}
	seen := map[string]string{}
	for _, x := range ids {
		k, _ := x.(string)
		if k == "" {
			return 0, bad
		}
		seen[k] = ""
	}
	if len(seen) != len(ids) {
		return 0, bad
	}
	var size int64
	for _, x := range backup {
		d := object(x)
		k, _ := d["component_id"].(string)
		n := number(d["byte_length"])
		h, _ := d["source_fingerprint_sha256"].(string)
		_, err := hex.DecodeString(h)
		if prev, ok := seen[k]; !ok || prev != "" || n <= 0 || n > (1<<60)-size || len(h) != 64 || err != nil {
			return 0, bad
		}
		size += n
		seen[k] = h
	}
	for _, x := range restore {
		d := object(x)
		k, _ := d["component_id"].(string)
		if seen[k] == "" || seen[k] != d["restored_fingerprint_sha256"] {
			return 0, bad
		}
		delete(seen, k)
	}
	return size, nil
}
