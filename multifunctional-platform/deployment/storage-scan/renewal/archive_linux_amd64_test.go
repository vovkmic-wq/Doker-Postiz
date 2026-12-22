package renewal

import (
	"os"
	"path/filepath"
	"syscall"
	"testing"
)

func TestArchive(t *testing.T) {
	for _, mode := range []string{"valid", "truncated", "damaged", "extra", "missing", "symlink", "hardlink", "fifo", "wrong_pin", "failed_restore"} {
		t.Run(mode, func(t *testing.T) {
			path := t.TempDir()
			dir := filepath.Join(path, "archive")
			f := filepath.Join(dir, "db.dump")
			other := filepath.Join(path, "old")
			must := func(err error) {
				if err != nil {
					t.Fatal(err)
				}
			}
			must(os.Mkdir(dir, 0700))
			raw := []byte("original")
			must(os.WriteFile(f, raw, 0600))
			d := func(schema string) document {
				return document{"schema": schema, "profile": "news", "instance_id": instance, "checkpoint_id": "sample"}
			}
			a := d("storage-backup-receipt-v1")
			a["state"] = "verified"
			a["verified_at"] = "2026-12-20T01:00:00Z"
			a["components"] = []document{{"artifact": "db.dump", "byte_length": len(raw), "component_id": "db", "source_fingerprint_sha256": digest(raw), "sha256": digest(raw)}}
			z := d("storage-restore-receipt-v1")
			z["state"] = "passed"
			z["verified_at"] = "2026-12-20T01:00:01Z"
			z["paused"] = true
			z["isolated"] = true
			z["backup_receipt_sha256"] = digest(canonical(a))
			z["components"] = []document{{"component_id": "db", "restored_fingerprint_sha256": digest(raw)}}
			y := d("storage-policy-v4")
			y["mandate"] = document{"components": []string{"db"}}
			switch mode {
			case "truncated":
				must(os.Truncate(f, 3))
			case "damaged":
				must(os.WriteFile(f, []byte("corrupt!"), 0600))
			case "extra":
				must(os.WriteFile(f+".part", raw, 0600))
			case "missing":
				must(os.Remove(f))
			case "symlink":
				must(os.Rename(f, other))
				must(os.Symlink(other, f))
			case "hardlink":
				must(os.Link(f, other))
			case "fifo":
				must(os.Remove(f))
				must(syscall.Mkfifo(f, 0600))
			case "failed_restore":
				z["state"] = "failed"
			}
			b := Bundle{Backup: canonical(a), Restore: canonical(z), Policy: canonical(y)}
			pins := [3]string{digest(b.Backup), digest(b.Restore), digest(b.Policy)}
			if mode == "wrong_pin" {
				pins[0] = pins[1]
			}
			root, err := os.Open(path)
			must(err)
			defer root.Close()
			report, err := CheckArchive(root, "sample", b, pins)
			if mode == "valid" {
				must(err)
				if report.Count != 1 || report.Bytes != 8 {
					t.Fatal(report)
				}
			} else if err == nil {
				t.Fatal("unexpected success")
			}
		})
	}
}
