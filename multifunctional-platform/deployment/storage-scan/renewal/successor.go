package renewal

import (
	"bytes"
	"errors"
	"regexp"
	"time"
)

// Transition contains independent local expectations, never values from the
// incoming manifest. Boundary comes from the coordinated recovery verifier.
type Transition struct {
	Current                                   Trust
	RenewalSequence                           int64
	RenewalHash                               string
	Policy, Tables, Readiness, Plan, Boundary string
	Project, PolicyKeyID                      string
	PolicyExpires, LastBackup                 time.Time
}

var validPin = regexp.MustCompile("^[0-9a-f]{64}$")

// InspectSuccessor is a read-only check for steady-state renewals. Callers must
// still verify the archive, mount and local state under the publication fence.
func InspectSuccessor(b Bundle, expected Transition, now time.Time) (Window, error) {
	invalid := errors.New("STORAGE_EVIDENCE_CHAIN")
	t := expected.Current
	if t.Sequence < 1 || expected.RenewalSequence < 1 || !validPin.MatchString(t.ManifestHash) ||
		!validPin.MatchString(expected.RenewalHash) || expected.LastBackup.IsZero() {
		return Window{}, invalid
	}
	p, r := decode(b.Manifest), decode(b.Renewal)
	if len(p) != 15 || len(r) != 7 || number(p["sequence"]) != t.Sequence+1 || p["previous_manifest_sha256"] != t.ManifestHash ||
		number(r["sequence"]) != expected.RenewalSequence+1 || r["previous_sha256"] != expected.RenewalHash {
		return Window{}, invalid
	}
	// The new digest identifies the candidate only. Inspect verifies both
	// signatures with the previously trusted keys before any decision.
	w, err := Inspect(b, Trust{t.Owner, t.Verifier, t.Sequence + 1, digest(b.Manifest)}, now)
	if err != nil {
		return Window{}, err
	}
	m := object(decode(b.Policy)["mandate"])
	rules := object(m["rules"])
	pins := object(p["pins"])
	fixed := map[string]string{"policy": expected.Policy, "tables": expected.Tables, "readiness": expected.Readiness, "plan": expected.Plan, "boundary": expected.Boundary}
	scope := errors.New("STORAGE_DELEGATION_SCOPE_INVALID")
	if len(pins) != 7 || expected.Project == "" || p["project"] != expected.Project ||
		expected.PolicyKeyID == "" || expected.PolicyKeyID == "news-storage-verifier" || p["policy_key_id"] != expected.PolicyKeyID ||
		rules["publication_authority"] != false || !bytes.Equal(canonical(rules["allowed_operations"]), canonical([]string{"new_collection", "new_preparation", "new_send"})) ||
		p["image_digest"] != rules["observer_image_digest"] || !validPin.MatchString(srcDigest(rules["observer_image_digest"])) {
		return Window{}, scope
	}
	for key, pin := range fixed {
		if !validPin.MatchString(pin) || pins[key] != pin {
			return Window{}, scope
		}
	}
	interval := number(m["interval_seconds"])
	ttl := interval
	if _, present := m["delegation_ttl_seconds"]; present {
		ttl = number(m["delegation_ttl_seconds"])
		if len(m) != 8 {
			return Window{}, scope
		}
	} else if len(m) != 7 {
		return Window{}, scope
	}
	age := min(number(rules["backup_max_age_seconds"]), number(rules["restore_max_age_seconds"]))
	if interval <= 0 || ttl < interval || interval >= age || ttl > age {
		return Window{}, errors.New("STORAGE_MANDATE_SCHEDULE")
	}
	issued, expires := stamp(p["issued_at"]), stamp(p["expires_at"])
	backup := stamp(decode(b.Backup)["verified_at"])
	// The backup interval limits issuance. Reads remain bounded by the
	// signed expiry and the evidence deadlines checked below.
	if !backup.After(expected.LastBackup) || !issued.Before(backup.Add(time.Duration(interval)*time.Second)) {
		return Window{}, errors.New("STORAGE_CHECKPOINT_NOT_ADVANCED")
	}
	if issued.After(now) || !now.Before(expires) || expires.After(w.Deadline) ||
		expires.After(issued.Add(time.Duration(ttl)*time.Second)) ||
		!expected.PolicyExpires.IsZero() && expires.After(expected.PolicyExpires) {
		return Window{}, errors.New("STORAGE_DELEGATION_TIME_INVALID")
	}
	return w, nil
}

func srcDigest(value any) string {
	s, _ := value.(string)
	if len(s) != 71 || s[:7] != "sha256:" {
		return ""
	}
	return s[7:]
}
