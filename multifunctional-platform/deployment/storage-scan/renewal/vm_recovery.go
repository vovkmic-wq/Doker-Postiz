package renewal

import (
	"errors"
	"regexp"
	"strings"
	"time"
)

var vmRecoveryArtifact = regexp.MustCompile("^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")

// VerifyVMRecovery checks the VM receipt pair against the trusted policy.
// The caller checks independent pins and files in the original checkpoint,
// whose directory also contains capture.json outside the receipt artifacts.
func VerifyVMRecovery(backup, restore, policy []byte) error {
	bad := errors.New("RENEWAL_VM_RECOVERY_INVALID")
	if len(backup) > 1<<20 || len(restore) > 1<<20 {
		return bad
	}
	a, z, y := decode(backup), decode(restore), decode(policy)
	if len(a) != 7 || len(z) != 10 || y["schema"] != "storage-policy-v4" ||
		a["schema"] != "storage-backup-receipt-v1" || z["schema"] != "storage-restore-receipt-v1" ||
		a["state"] != "verified" || z["state"] != "passed" || z["isolated"] != true || z["paused"] != true ||
		z["backup_receipt_sha256"] != digest(backup) {
		return bad
	}
	for _, d := range []document{a, z, y} {
		if d["instance_id"] != instance || d["profile"] != "news" {
			return bad
		}
	}
	cp, _ := a["checkpoint_id"].(string)
	if !captureID.MatchString(cp) || z["checkpoint_id"] != cp {
		return bad
	}
	at, _ := a["verified_at"].(string)
	zt, _ := z["verified_at"].(string)
	start, end := stamp(at), stamp(zt)
	if !strings.HasSuffix(at, "Z") || !strings.HasSuffix(zt, "Z") || start.IsZero() || start.Year() < 1 || end.Before(start) || end.After(time.Now()) {
		return bad
	}
	ids := list(object(y["mandate"])["components"])
	if len(ids) < 1 || len(ids) > 64 {
		return bad
	}
	for _, id := range ids {
		name, _ := id.(string)
		if !captureID.MatchString(name) {
			return bad
		}
	}
	rows, results := list(a["components"]), list(z["components"])
	if _, e := components(ids, rows, results); e != nil {
		return e
	}
	seen := map[string]bool{}
	for _, v := range rows {
		row := object(v)
		name, _ := row["artifact"].(string)
		hash, _ := row["sha256"].(string)
		fingerprint, _ := row["source_fingerprint_sha256"].(string)
		if len(row) != 5 || !vmRecoveryArtifact.MatchString(name) || seen[name] || !validPin.MatchString(hash) || !validPin.MatchString(fingerprint) {
			return bad
		}
		seen[name] = true
	}
	for _, v := range results {
		if len(object(v)) != 2 {
			return bad
		}
	}
	return nil
}
