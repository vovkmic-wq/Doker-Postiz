package renewal

import (
	"encoding/base64"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestImport(t *testing.T) {
	for _, mode := range []string{"restart", "changed", "space", "duplicate", "waiting", "malformed"} {
		t.Run(mode, func(t *testing.T) {
			root := filepath.Join(t.TempDir(), "import")
			cp := "news-vm113-000000000000"
			var ids []string
			var backup, restore []document
			data := []byte("body")
			h := digest(data)
			for i := 0; i < 14; i++ {
				id := fmt.Sprintf("db-%d", i)
				ids = append(ids, id)
				backup = append(backup, document{"artifact": id + ".dump", "component_id": id, "byte_length": len(data), "source_fingerprint_sha256": h, "sha256": h})
				restore = append(restore, document{"component_id": id, "restored_fingerprint_sha256": h})
			}
			if mode == "duplicate" {
				backup[1]["artifact"] = "db-0.dump"
			}
			doc := func(schema string) document {
				return document{"profile": "news", "instance_id": instance, "checkpoint_id": cp, "schema": schema}
			}
			a := doc("storage-backup-receipt-v1")
			a["components"] = backup
			a["state"] = "verified"
			a["verified_at"] = "2026-12-20T01:00:00Z"
			z := doc("storage-restore-receipt-v1")
			z["components"] = restore
			z["state"] = "passed"
			z["verified_at"] = "2026-12-20T01:00:01Z"
			z["isolated"] = true
			z["paused"] = true
			z["backup_receipt_sha256"] = digest(canonical(a))
			y := doc("storage-policy-v4")
			y["mandate"] = document{"components": ids}
			files, hashes := document{}, document{}
			for _, name := range required {
				raw := []byte("{}")
				switch name {
				case "backup":
					raw = canonical(a)
				case "restore":
					raw = canonical(z)
				case "policy":
					raw = canonical(y)
				}
				files[name] = base64.StdEncoding.EncodeToString(raw)
				hashes[name] = digest(raw)
			}
			ready := document{"state": "ready", "sequence": 20, "previous": h, "documents": files, "sha256": hashes}
			reads, chunks := 0, 0
			get := func(op string) ([]byte, error) {
				if op == "next-docs" {
					reads++
					if mode == "malformed" {
						return []byte(`{"sequence":20,"state":"ready","state":"waiting"}`), nil
					}
					if mode == "waiting" || mode == "changed" && reads > 1 {
						return []byte(`{"sequence":20,"state":"waiting"}`), nil
					}
					return canonical(ready), nil
				}
				if !strings.HasPrefix(op, "part:20:") {
					t.Fatal(op)
				}
				chunks++
				return canonical(packet(h, 0, data)), nil
			}
			run := func() (string, error) {
				return Import(root, digest(canonical(y)), get, func(n int64) bool { return n == 56 && mode != "space" })
			}
			result, err := run()
			receipt := filepath.Join(root, cp, "transfer.json")
			if mode != "restart" {
				if (err == nil) != (mode == "waiting") {
					t.Fatal(result, err)
				}
				if _, e := os.Stat(receipt); !os.IsNotExist(e) {
					t.Fatal("premature receipt")
				}
				return
			}
			if err != nil || chunks != 14 {
				t.Fatal(err, chunks)
			}
			b, e := os.ReadFile(receipt)
			if e != nil || !strings.HasPrefix(string(b), `{"checkpoint": "news-vm113-000000000000", "previous": "`) {
				t.Fatal(e)
			}
			if _, err = run(); err != nil || chunks != 14 {
				t.Fatal("repeated transfer", err, chunks)
			}
		})
	}
}
