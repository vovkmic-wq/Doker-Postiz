package renewal

import (
	"context"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestCaptureSearchFake(t *testing.T) {
	for _, mode := range []string{"ok", "bad_name", "wrong_container", "readonly", "duplicate_mount", "repository", "lost", "partial", "bad_uuid", "failed", "changed_mount", "changed_repo", "existing"} {
		t.Run(mode, func(t *testing.T) {
			root := t.TempDir()
			src, e := os.MkdirTemp("/dev/shm", "news-search-test-")
			if e != nil {
				t.Fatal(e)
			}
			defer os.RemoveAll(src)
			if e = os.WriteFile(filepath.Join(src, "index-0"), []byte("repo"), 0600); e != nil {
				t.Fatal(e)
			}
			dir := filepath.Join(root, "news-vm113-123456abcdef")
			if e = os.Mkdir(dir, 0700); e != nil {
				t.Fatal(e)
			}
			cid := strings.Repeat("b", 64)
			out := filepath.Join(dir, filepath.Base(dir)+".elastic-repo.tar")
			if mode == "existing" {
				if e = os.WriteFile(out, []byte("old"), 0600); e != nil {
					t.Fatal(e)
				}
			}
			snapshot := "sample"
			if mode == "bad_name" {
				snapshot = "../test"
			}
			checks, reads, puts := 0, 0, 0
			run := func(ctx context.Context, in io.Reader, a ...string) ([]byte, error) {
				if a[0] == "inspect" {
					checks++
					if strings.Join(a, " ") != "inspect --type container "+cid {
						t.Fatal(a)
					}
					id := cid
					if mode == "wrong_container" {
						id = "other"
					}
					mount := document{"Destination": searchRepositoryMount, "RW": mode != "readonly", "Source": src}
					if mode == "changed_mount" && checks == 2 {
						mount["Source"] = "/other"
					}
					rows := []document{mount}
					if mode == "duplicate_mount" {
						rows = append(rows, mount)
					}
					return canonical([]document{{"Id": id, "Mounts": rows}}), nil
				}
				if a[0] != "exec" || a[2] != cid || a[3] != "curl" {
					t.Fatal(a)
				}
				const uri = "http://127.0.0.1:9200/_snapshot/repo"
				switch a[len(a)-1] {
				case uri:
					reads++
					if a[10] != "GET" || in != nil {
						t.Fatal(a)
					}
					location := searchRepositoryMount
					if mode == "repository" || mode == "changed_repo" && reads == 2 {
						location = "/unknown"
					}
					return canonical(document{"repo": document{"type": "fs", "settings": document{"location": location}}}), nil
				case uri + "/sample?wait_for_completion=true":
					puts++
					if a[10] != "PUT" || in == nil {
						t.Fatal(a)
					}
					b, e := io.ReadAll(in)
					if e != nil || string(b) != string(canonical(document{"indices": searchRestoreIndex, "include_global_state": false})) {
						t.Fatal(e, string(b))
					}
					row := document{"snapshot": "sample", "state": "SUCCESS", "uuid": "test-id", "indices": []string{searchRestoreIndex}, "shards": document{"successful": 1, "failed": 0}}
					switch mode {
					case "lost":
						return nil, io.ErrUnexpectedEOF
					case "partial":
						row["state"] = "PARTIAL"
					case "bad_uuid":
						row["uuid"] = ""
					case "failed":
						object(row["shards"])["failed"] = 1
					}
					return canonical(document{"snapshot": row}), nil
				}
				t.Fatal(a)
				return nil, nil
			}
			invoke := func() (document, error) {
				return captureSearch(context.Background(), cid, "repo", snapshot, src, dir, run)
			}
			d, e := invoke()
			if mode == "ok" {
				if e != nil || checks != 2 || reads != 2 || puts != 1 || d["snapshot_uuid"] != "test-id" || d["successful_shards"] != int64(1) || d["artifact"] != filepath.Base(out) || d["source_entry_count"] != 2 {
					t.Fatal(d, e, checks, reads, puts)
				}
				data, e := os.ReadFile(out)
				if e != nil || digest(data) != d["artifact_sha256"] {
					t.Fatal(e)
				}
				if _, e = os.Lstat(filepath.Join(dir, ".elastic-repo.intent")); !os.IsNotExist(e) {
					t.Fatal("intent persisted on success")
				}
				if _, e = invoke(); e == nil || puts != 1 {
					t.Fatal("repeat")
				}
				return
			}
			if e == nil || d != nil {
				t.Fatal("accepted", mode)
			}
			switch mode {
			case "lost", "partial", "bad_uuid", "failed", "changed_mount", "changed_repo":
				if !errors.Is(e, searchCaptureUnknown) || puts != 1 {
					t.Fatal(e, puts)
				}
				if _, e = invoke(); !errors.Is(e, searchCaptureUnknown) || puts != 1 {
					t.Fatal("unknown retried", e, puts)
				}
			default:
				if puts != 0 {
					t.Fatal("unexpected PUT")
				}
			}
			if mode == "existing" {
				b, e := os.ReadFile(out)
				if e != nil || string(b) != "old" {
					t.Fatal("overwritten")
				}
			} else if _, e = os.Stat(out); !os.IsNotExist(e) {
				t.Fatal("unexpected archive")
			}
		})
	}
}
