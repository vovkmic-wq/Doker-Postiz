package renewal

import (
	"strings"
	"testing"
)

func TestVerifyVMRecovery(t *testing.T) {
	for _, mode := range []string{"valid", "bad_time", "bad_scope", "foreign", "id", "paused", "isolated", "pin", "future", "reverse", "offset", "extra", "invalid_name", "duplicate", "hash", "fingerprint", "size", "result", "source", "mismatch", "unknown", "invalid_component", "too_many", "missing", "malformed", "oversize", "duplicate_key"} {
		t.Run(mode, func(t *testing.T) {
			a := document{"schema": "storage-backup-receipt-v1", "instance_id": instance, "profile": "news", "checkpoint_id": "cp-1", "verified_at": "2020-01-01T00:00:00Z", "state": "verified"}
			z := document{"schema": "storage-restore-receipt-v1", "instance_id": instance, "profile": "news", "checkpoint_id": "cp-1", "verified_at": "2020-01-01T00:00:01Z", "state": "passed", "isolated": true, "paused": true}
			m := document{"components": []string{"db", "wal"}}
			p := document{"schema": "storage-policy-v4", "instance_id": instance, "profile": "news", "mandate": m}
			rows, results := []document{}, []document{}
			for _, name := range []string{"db", "wal"} {
				h := digest([]byte(name))
				rows = append(rows, document{"component_id": name, "artifact": name + ".dump", "byte_length": 12, "sha256": digest(nil), "source_fingerprint_sha256": h})
				results = append(results, document{"component_id": name, "restored_fingerprint_sha256": h})
			}
			a["components"] = rows
			z["components"] = []document{results[1], results[0]}
			switch mode {
			case "bad_time":
				a["verified_at"] = "invalidZ"
			case "bad_scope":
				p["profile"] = "other"
			case "foreign":
				z["instance_id"] = "other"
			case "id":
				a["checkpoint_id"] = "!"
				z["checkpoint_id"] = "!"
			case "paused":
				z["paused"] = 1
			case "isolated":
				z["isolated"] = false
			case "future":
				z["verified_at"] = "9999-12-01T00:00:00Z"
			case "reverse":
				a["verified_at"] = "2020-01-01T00:01:00Z"
			case "offset":
				a["verified_at"] = "2020-01-01T00:00:00+00:00"
			case "extra":
				z["extra"] = nil
			case "invalid_name":
				rows[0]["artifact"] = "../db"
			case "duplicate":
				rows[0]["artifact"] = rows[1]["artifact"]
			case "hash":
				rows[0]["sha256"] = strings.Repeat("A", 64)
			case "fingerprint":
				rows[0]["source_fingerprint_sha256"] = strings.Repeat("B", 64)
				results[0]["restored_fingerprint_sha256"] = strings.Repeat("B", 64)
			case "size":
				rows[0]["byte_length"] = true
			case "result":
				results[0]["extra"] = 1
			case "source":
				rows[1]["extra"] = 1
			case "mismatch":
				results[1]["restored_fingerprint_sha256"] = digest(nil)
			case "unknown":
				m["components"] = []string{"db", "else"}
			case "invalid_component":
				m["components"] = []string{"db", "!"}
				rows[1]["component_id"] = "!"
				results[1]["component_id"] = "!"
			case "too_many":
				m["components"] = make([]string, 65)
			case "missing":
				a["components"] = rows[:1]
			case "malformed":
				z["checkpoint_id"] = []any{}
			}
			raw := canonical(a)
			if mode == "oversize" {
				raw = make([]byte, 1<<20+1)
			}
			if mode == "duplicate_key" {
				raw = append([]byte(`{"state":"verified",`), raw[1:]...)
			}
			z["backup_receipt_sha256"] = digest(raw)
			if mode == "pin" {
				z["backup_receipt_sha256"] = digest(nil)
			}
			if err := VerifyVMRecovery(raw, canonical(z), canonical(p)); (err == nil) != (mode == "valid") {
				t.Fatalf("unexpected result %v", err)
			}
		})
	}
}
