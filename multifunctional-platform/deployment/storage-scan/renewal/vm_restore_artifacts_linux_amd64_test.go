package renewal

import (
	"context"
	"os"
	"path/filepath"
	"syscall"
	"testing"
)

func TestReadRestoreArtifacts(t *testing.T) {
	for _, mode := range []string{"valid", "pin", "instance", "checkpoint", "schema", "state", "profile", "fence", "phase", "time", "extra", "missing", "duplicate", "inner", "fact_hash", "unknown", "filename", "samefile", "bytes", "size", "missing_size", "hash", "link", "hardlink", "fifo", "capture_link", "capture_hardlink", "directory_link", "ancestor_link", "duplicate_key", "large", "cancel"} {
		t.Run(mode, func(t *testing.T) {
			must := func(e error) {
				t.Helper()
				if e != nil {
					t.Fatal(e)
				}
			}
			dir := t.TempDir()
			cp := "news-vm113-111122223333"
			root := filepath.Join(dir, "archive", cp)
			must(os.MkdirAll(root, 0700))
			var rows, checks []document
			for _, id := range restoreComponents {
				name := id + ".bin"
				data := []byte(id)
				must(os.WriteFile(filepath.Join(root, name), data, 0600))
				d := document{"artifact": name, "artifact_sha256": digest(data), "component_id": id, "byte_length": len(data)}
				rows = append(rows, document{"component_id": id, "facts": document{"facts": d, "facts_sha256": digest(canonical(d))}, "started_at": "2020-01-01T00:00:00Z", "finished_at": "2020-01-01T00:00:01Z"})
				checks = append(checks, document{"component_id": id, "phase": "before", "checked_at": "2020-01-01T00:00:00Z"}, document{"component_id": id, "phase": "after", "checked_at": "2020-01-01T00:00:01Z"})
			}
			c := document{"schema": "storage-checkpoint-capture-evidence-v2", "profile": "news", "instance_id": instance, "checkpoint_id": cp, "state": "captured_unsigned", "captures": rows, "quiescence_checks": checks, "fence_id": "fence:" + cp}
			envelope := object(rows[0]["facts"])
			d := object(envelope["facts"])
			path := filepath.Join(root, d["artifact"].(string))
			link := func(path string) { must(os.Rename(path, path+".old")); must(os.Symlink(path+".old", path)) }
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			switch mode {
			case "instance":
				c["instance_id"] = "other"
			case "checkpoint":
				c["checkpoint_id"] = "other"
			case "profile", "state", "schema":
				c[mode] = "other"
			case "fence":
				c["fence_id"] = ".."
			case "phase":
				checks[2]["phase"] = "after"
			case "time":
				checks[0]["checked_at"] = "changed"
			case "extra":
				checks[0]["x"] = 0
			case "missing":
				c["captures"] = rows[1:]
			case "duplicate":
				rows[1] = rows[0]
			case "inner":
				d["component_id"] = "other"
			case "unknown":
				rows[0]["component_id"] = "bad"
				d["component_id"] = "bad"
			case "filename":
				d["artifact"] = "../x"
			case "samefile":
				d["artifact"] = restoreComponents[1] + ".bin"
			case "size":
				d["byte_length"] = 999
			case "missing_size":
				delete(d, "byte_length")
			case "hash":
				d["artifact_sha256"] = digest(nil)
			case "bytes":
				must(os.WriteFile(path, make([]byte, len(restoreComponents[0])), 0600))
			case "link":
				link(path)
			case "hardlink":
				must(os.Link(path, path+".copy"))
			case "fifo":
				must(os.Remove(path))
				must(syscall.Mkfifo(path, 0600))
			case "cancel":
				cancel()
			}
			envelope["facts_sha256"] = digest(canonical(d))
			if mode == "fact_hash" {
				envelope["facts_sha256"] = digest(nil)
			}
			raw := canonical(c)
			if mode == "duplicate_key" {
				raw = append([]byte(`{"profile":"news",`), raw[1:]...)
			}
			if mode == "large" {
				raw = make([]byte, (4<<20)+1)
			}
			receipt := filepath.Join(root, "capture.json")
			must(os.WriteFile(receipt, raw, 0600))
			pin := digest(raw)
			switch mode {
			case "pin":
				pin = digest(nil)
			case "capture_link":
				link(receipt)
			case "capture_hardlink":
				must(os.Link(receipt, receipt+".copy"))
			case "directory_link":
				link(root)
			case "ancestor_link":
				link(filepath.Dir(root))
			}
			capture, facts, paths, e := readRestoreArtifacts(ctx, root, pin)
			if mode != "valid" {
				if e == nil || capture != nil || facts != nil || paths != nil {
					t.Fatal("invalid accepted")
				}
				return
			}
			if e != nil || len(paths) != 14 || len(facts) != 14 || capture["checkpoint_id"] != cp {
				t.Fatal(e)
			}
			for _, id := range restoreComponents {
				if paths[id] != filepath.Join(root, id+".bin") || facts[id]["component_id"] != id {
					t.Fatal(id)
				}
			}
		})
	}
}
