package renewal

import (
	"context"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestRestoreSearchFake(t *testing.T) {
	for _, mode := range []string{"ok", "bad_name", "link", "occupied", "uuid", "shard", "missing", "failed", "boolean", "negative", "malformed", "unknown", "partial_count", "missing_count_status"} {
		t.Run(mode, func(t *testing.T) {
			repo := t.TempDir()
			file := filepath.Join(repo, "index-0")
			if e := os.WriteFile(file, []byte("repo"), 0600); e != nil {
				t.Fatal(e)
			}
			detail := document{"index": searchRestoreIndex, "snapshot": "sample", "snapshot_uuid": "valid", "successful_shards": 1}
			if mode == "bad_name" {
				detail["snapshot"] = "../bad"
			}
			if mode == "link" {
				if e := os.Symlink(file, filepath.Join(repo, "link")); e != nil {
					t.Fatal(e)
				}
			}
			cid := strings.Repeat("a", 64)
			started, removed, posts := 0, 0, 0
			run := func(ctx context.Context, in io.Reader, a ...string) ([]byte, error) {
				switch a[0] {
				case "run":
					started++
					cmd := strings.Join(a, " ")
					for _, part := range []string{"--network none", "--memory 700m", "--cpus 0.75", "src=" + repo + ",dst=/snapshot,readonly"} {
						if !strings.Contains(cmd, part) {
							t.Fatal(cmd)
						}
					}
					return []byte(cid), nil
				case "ps":
					if removed == 0 {
						return []byte(cid), nil
					}
					return nil, nil
				case "rm":
					if a[len(a)-1] != cid {
						t.Fatal("wrong cleanup")
					}
					removed++
					return nil, nil
				case "exec":
					if a[2] != cid || a[3] != "curl" || !strings.HasPrefix(a[len(a)-1], "http://127.0.0.1:9200/") {
						t.Fatal(a)
					}
				default:
					t.Fatal(a)
				}
				var body []byte
				if in != nil {
					body, _ = io.ReadAll(in)
				}
				row := document{"indices": []string{searchRestoreIndex}, "shards": document{"failed": 0, "successful": 1}, "uuid": "valid", "state": "SUCCESS"}
				switch strings.TrimPrefix(a[len(a)-1], "http://127.0.0.1:9200/") {
				case "_cluster/health?wait_for_status=yellow&timeout=2s":
					if mode == "malformed" {
						return []byte("oops"), nil
					}
					return canonical(document{"status": "yellow"}), nil
				case "_alias":
					if mode == "occupied" {
						return canonical(document{searchRestoreIndex: document{}}), nil
					}
					return []byte("{}"), nil
				case "_snapshot/rehearsal":
					if a[10] != "PUT" || object(decode(body)["settings"])["readonly"] != true {
						t.Fatal(a, string(body))
					}
					return []byte("{}"), nil
				case "_snapshot/rehearsal/sample":
					if mode == "uuid" {
						row["uuid"] = "different"
					}
					if mode == "shard" {
						object(row["shards"])["successful"] = 2
					}
					if mode == "missing" {
						delete(object(row["shards"]), "failed")
					}
					return canonical(document{"snapshots": []document{row}}), nil
				case "_snapshot/rehearsal/sample/_restore?wait_for_completion=true":
					posts++
					if a[10] != "POST" || decode(body)["include_global_state"] != false || decode(body)["indices"] != searchRestoreIndex {
						t.Fatal(a, string(body))
					}
					if mode == "failed" {
						object(row["shards"])["failed"] = 1
					}
					if mode == "unknown" {
						return nil, io.ErrUnexpectedEOF
					}
					return canonical(document{"snapshot": row}), nil
				case searchRestoreIndex + "/_count":
					if mode == "boolean" {
						return []byte(`{"count":false}`), nil
					}
					if mode == "negative" {
						return []byte(`{"count":-1}`), nil
					}
					if mode == "partial_count" {
						return []byte(`{"count":0,"_shards":{"failed":1,"total":1,"successful":0}}`), nil
					}
					if mode == "missing_count_status" {
						return []byte(`{"count":0}`), nil
					}
					return []byte(`{"count":0,"_shards":{"failed":0,"total":1,"successful":1}}`), nil
				default:
					t.Fatal(a)
				}
				return nil, nil
			}
			err := restoreSearch(context.Background(), run, "sha256:"+cid, repo, detail)
			if (err == nil) != (mode == "ok") || started != removed || posts > 1 {
				t.Fatal(err, started, removed, posts)
			}
			switch mode {
			case "bad_name", "link":
				if started != 0 {
					t.Fatal("unsafe start")
				}
			case "uuid", "shard", "missing", "occupied", "malformed":
				if posts != 0 || started != 1 {
					t.Fatal("invalid snapshot restored")
				}
			default:
				if posts != 1 {
					t.Fatal("restore call count", posts)
				}
			}
		})
	}
}
