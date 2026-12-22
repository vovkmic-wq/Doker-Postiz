package renewal

import (
	"errors"
	"sort"
	"strings"
	"time"
)

// A successful restore has different evidence for each artifact type.
func restoreReceiptField(id string) string {
	switch id {
	case "news-roles", "control-roles", "postiz-roles", "redis":
		return "artifact_sha256"
	case "news-0", "control-0", "postiz-0", "postiz-1":
		return "source_fingerprint_sha256"
	case "hourly-articles", "logs", "media", "state", "uploads", "elastic-repo":
		return "source_inventory_sha256"
	default:
		return ""
	}
}

func buildRestoreReceipts(capture document, verified map[string]string, restoredAt time.Time) ([]byte, error) {
	bad := errors.New("STORAGE_RESTORE_COMPONENT_SCOPE_MISMATCH")
	cp, _ := capture["checkpoint_id"].(string)
	if capture["schema"] != "storage-checkpoint-capture-evidence-v2" || capture["state"] != "captured_unsigned" || capture["instance_id"] != instance || capture["profile"] != "news" || !checkpointName.MatchString(cp) {
		return nil, errors.New("STORAGE_RESTORE_CAPTURE_SCOPE_MISMATCH")
	}
	closed, _ := object(capture["capture_interval"])["closed_at"].(string)
	end := stamp(closed)
	restoredAt = restoredAt.UTC().Truncate(time.Microsecond)
	if !strings.HasSuffix(closed, "Z") || end.IsZero() || end.Year() < 1 || restoredAt.Year() > 9999 || restoredAt.Before(end) {
		return nil, errors.New("STORAGE_RESTORE_TIMESTAMP_INVALID")
	}
	rows := list(capture["captures"])
	if len(rows) != 14 || len(verified) != 14 {
		return nil, bad
	}
	facts := map[string]document{}
	used := map[string]bool{}
	ids := make([]string, 0, len(rows))
	for _, item := range rows {
		row := object(item)
		id, _ := row["component_id"].(string)
		envelope := object(row["facts"])
		f := object(envelope["facts"])
		field := restoreReceiptField(id)
		name, _ := f["artifact"].(string)
		hash, _ := f["artifact_sha256"].(string)
		if field == "" || facts[id] != nil || f["component_id"] != id || envelope["facts_sha256"] != digest(canonical(f)) ||
			!vmRecoveryArtifact.MatchString(name) || used[name] || number(f["byte_length"]) < 1 || !validPin.MatchString(hash) ||
			!validPin.MatchString(verified[id]) || f[field] != verified[id] {
			return nil, bad
		}
		used[name] = true
		facts[id] = f
		ids = append(ids, id)
	}
	var source, results []document
	sort.Strings(ids)
	for _, id := range ids {
		f := facts[id]
		source = append(source, document{"component_id": id, "artifact": f["artifact"], "byte_length": f["byte_length"], "sha256": f["artifact_sha256"], "source_fingerprint_sha256": verified[id]})
		results = append(results, document{"component_id": id, "restored_fingerprint_sha256": verified[id]})
	}
	backup := canonical(document{"instance_id": instance, "profile": "news", "checkpoint_id": cp, "schema": "storage-backup-receipt-v1", "state": "verified", "verified_at": closed, "components": source})
	restore := canonical(document{"instance_id": instance, "profile": "news", "checkpoint_id": cp, "schema": "storage-restore-receipt-v1", "state": "passed", "backup_receipt_sha256": digest(backup), "isolated": true, "paused": true, "verified_at": utcStamp(restoredAt), "components": results})
	return canonical(document{"backup": string(backup), "restore": string(restore), "scope": "isolated_no_sender", "components": 14}), nil
}
