package renewal

import (
	"encoding/json"
	"strings"
	"testing"
	"time"
)

func TestBuildRestoreReceipts(t *testing.T) {
	const cp = "news-vm113-123456abcdef"
	ids := strings.Fields("news-roles news-0 control-roles control-0 postiz-roles postiz-0 postiz-1 hourly-articles logs media state uploads redis elastic-repo")
	policy := canonical(document{"schema": "storage-policy-v4", "instance_id": instance, "profile": "news", "mandate": document{"components": ids}})
	for _, mode := range []string{"valid", "missing", "extra", "duplicate", "unknown", "early", "bad_time", "foreign", "tamper", "path", "duplicate_file", "size", "wrong_role", "wrong_db", "wrong_redis", "wrong_inventory", "wrong_search"} {
		t.Run(mode, func(t *testing.T) {
			var rows []any
			verified := map[string]string{}
			for _, id := range ids {
				hash := digest([]byte(id))
				f := document{"component_id": id, "artifact": id + ".dump", "byte_length": json.Number("12"), "artifact_sha256": hash}
				fp := digest([]byte("fp:" + id))
				switch {
				case strings.HasSuffix(id, "-roles") || id == "redis":
					fp = hash
				case strings.HasSuffix(id, "-0") || strings.HasSuffix(id, "-1"):
					f["source_fingerprint_sha256"] = fp
				default:
					f["source_inventory_sha256"] = fp
				}
				verified[id] = fp
				rows = append(rows, document{"component_id": id, "facts": document{"facts": f, "facts_sha256": digest(canonical(f))}})
			}
			interval := document{"closed_at": "2020-01-01T00:00:00Z"}
			d := document{"instance_id": instance, "profile": "news", "schema": "storage-checkpoint-capture-evidence-v2", "state": "captured_unsigned", "checkpoint_id": cp, "capture_interval": interval, "captures": rows}
			when := time.Date(2020, 1, 1, 3, 0, 1, 100000000, time.FixedZone("MSK", 3*3600))
			envelope := object(object(rows[0])["facts"])
			f := object(envelope["facts"])
			switch mode {
			case "missing":
				delete(verified, "news-0")
			case "extra":
				verified["extra"] = digest(nil)
			case "duplicate":
				rows[1] = rows[0]
			case "unknown":
				object(rows[0])["component_id"] = "unknown"
			case "early":
				when = when.Add(-time.Hour)
			case "bad_time":
				interval["closed_at"] = "invalidZ"
			case "foreign":
				d["instance_id"] = "other"
			case "tamper":
				envelope["facts_sha256"] = digest(nil)
			case "path":
				f["artifact"] = "../roles"
			case "duplicate_file":
				f["artifact"] = "news-0.dump"
			case "size":
				f["byte_length"] = json.Number("0")
			case "wrong_role":
				verified["control-roles"] = digest(nil)
			case "wrong_db":
				verified["postiz-1"] = digest(nil)
			case "wrong_redis":
				verified["redis"] = digest(nil)
			case "wrong_inventory":
				verified["media"] = digest(nil)
			case "wrong_search":
				verified["elastic-repo"] = digest(nil)
			}
			if mode != "tamper" {
				envelope["facts_sha256"] = digest(canonical(f))
			}
			raw, e := buildRestoreReceipts(d, verified, when)
			if mode != "valid" {
				if raw != nil || e == nil {
					t.Fatal("invalid receipt")
				}
				return
			}
			if e != nil {
				t.Fatal(e)
			}
			a, z, e := ParseRestoreOutput(raw, policy, cp)
			if e != nil {
				t.Fatal(e)
			}
			// Python restore_news_checkpoint encodings for this fixture.
			if digest(a) != "8a00549cebc091e578ae07680fdcdf706317a446746b128c1cc6ed0c5cc5e545" || digest(z) != "659c6f736342f61ca0ae3ef8f7e3d0c4d0aea2bc1561de4696bf3109a012f943" {
				t.Fatal("receipt bytes changed")
			}
		})
	}
}
