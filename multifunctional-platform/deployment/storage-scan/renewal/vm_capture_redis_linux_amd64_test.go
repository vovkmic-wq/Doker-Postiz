package renewal

import (
	"context"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func redisTestDir(t *testing.T) string {
	t.Helper()
	dir, e := os.MkdirTemp("/dev/shm", "redis-checkpoint-")
	if e != nil {
		t.Fatal(e)
	}
	t.Cleanup(func() { os.RemoveAll(dir) })
	return dir
}
func TestCaptureRedis(t *testing.T) {
	for _, mode := range []string{"ok", "clients", "clients_after", "missing", "duplicate", "generation", "stopped", "network", "mount", "two", "bad_id", "bad_cli", "bad_time", "bad_limit", "same", "private", "header", "oversize", "exit", "exists", "race", "tamper", "cancel"} {
		t.Run(mode, func(t *testing.T) {
			id := strings.Repeat("a", 64)
			x := RedisRdbTarget{ComponentID: "redis", ContainerID: id, ImageID: "sha256:" + id, ComposeProject: "demo", ComposeService: "redis", NetworkMode: "none", VolumeName: "redis-data", SourcePath: t.TempDir(), ArchiveDirectory: redisTestDir(t)}
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			switch mode {
			case "bad_id":
				x.ContainerID = "other"
			case "bad_cli":
				x.RedisCLI = "../x"
			case "bad_time":
				x.TimeoutSeconds = 601
			case "bad_limit":
				x.MaxArchiveBytes = 1
			case "same":
				x.SourcePath = x.ArchiveDirectory
			case "private":
				if e := os.Chmod(x.ArchiveDirectory, 0755); e != nil {
					t.Fatal(e)
				}
			case "oversize":
				x.MaxArchiveBytes = 9
			}
			path := filepath.Join(x.ArchiveDirectory, "cp.redis.rdb")
			existing := func() {
				if e := os.WriteFile(path, []byte("existing"), 0600); e != nil {
					t.Fatal(e)
				}
			}
			if mode == "exists" {
				existing()
			}
			inspections, clients, dumps := 0, 0, 0
			run := func(ctx context.Context, in io.Reader, args ...string) ([]byte, error) {
				if _, ok := ctx.Deadline(); !ok {
					t.Fatal("no timeout")
				}
				if args[0] == "inspect" {
					inspections++
					if args[3] != "--format" || strings.Contains(args[4], "Env") || args[5] != id {
						t.Fatal("unsafe inspect")
					}
					m := document{"Type": "volume", "Destination": "/data", "Name": x.VolumeName, "Source": x.SourcePath, "RW": true}
					row := document{"Id": id, "Image": x.ImageID, "Network": "none", "Project": "demo", "Service": "redis", "Running": true, "StartedAt": "a", "Pid": 42, "RestartCount": 0, "Mounts": []document{m}}
					switch mode {
					case "generation":
						row["Pid"] = inspections
					case "stopped":
						row["Running"] = false
					case "network":
						row["Network"] = "other"
					case "mount":
						m["RW"] = false
					case "two":
						row["Mounts"] = []document{m, m}
					case "tamper":
						if inspections == 2 {
							files, e := os.ReadDir(x.ArchiveDirectory)
							if e != nil || len(files) != 1 {
								t.Fatal("scratch")
							}
							if e = os.WriteFile(filepath.Join(x.ArchiveDirectory, files[0].Name()), []byte("REDIS0001BAD"), 0600); e != nil {
								t.Fatal(e)
							}
						}
					}
					return canonical(row), nil
				}
				if strings.Join(args, " ") != "exec "+id+" redis-cli --raw INFO clients" {
					t.Fatal(args)
				}
				clients++
				if mode == "clients" || mode == "clients_after" && clients == 2 {
					return []byte("connected_clients:2"), nil
				}
				if mode == "duplicate" {
					return []byte("connected_clients:1\nconnected_clients:1"), nil
				}
				if mode == "missing" {
					return nil, nil
				}
				return []byte("# Clients\r\nconnected_clients:1\r\n"), nil
			}
			const data = "REDIS0001abc"
			dump := func(_ context.Context, tgt RedisRdbTarget, w io.Writer) error {
				dumps++
				if mode == "race" {
					existing()
				}
				if mode == "exit" {
					return errors.New("failed")
				}
				if mode == "cancel" {
					cancel()
				}
				if mode == "header" {
					_, e := io.WriteString(w, "badheader")
					return e
				}
				_, e := io.WriteString(w, data)
				return e
			}
			facts, e := captureRedis(ctx, "cp", x, run, dump)
			if mode == "ok" {
				if e != nil || inspections != 2 || clients != 2 || dumps != 1 || facts["artifact_sha256"] != digest([]byte(data)) || number(facts["byte_length"]) != int64(len(data)) || facts["artifact"] != "cp.redis.rdb" || facts["artifact_kind"] != "redis-rdb" {
					t.Fatal(facts, e)
				}
				st, e := os.Stat(path)
				if e != nil || st.Mode().Perm() != 0600 {
					t.Fatal("mode")
				}
				return
			}
			if e == nil || facts != nil {
				t.Fatal("accepted invalid Redis")
			}
			if mode == "exists" || mode == "race" {
				b, e := os.ReadFile(path)
				if e != nil || string(b) != "existing" || mode == "exists" && dumps > 0 {
					t.Fatal("existing overwritten")
				}
				return
			}
			files, e := os.ReadDir(x.ArchiveDirectory)
			if e != nil || len(files) != 0 {
				t.Fatal("leftover")
			}
		})
	}
}

func TestCaptureRedisDisposable(t *testing.T) {
	image := os.Getenv("NEWS_DISPOSABLE_REDIS_IMAGE")
	if image == "" {
		t.Skip("requires disposable Redis")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	dir := redisTestDir(t)
	run := localRestoreDocker
	err := isolatedRestore(ctx, run, image, "128m", []string{"--label", "com.docker.compose.project=redis-capture-test", "--label", "com.docker.compose.service=redis"}, []string{"redis-server", "--dir", "/data", "--bind", "127.0.0.1"}, func(id string) error {
		if e := WaitForRestore(ctx, 20*time.Second, func(c context.Context) (bool, error) {
			raw, e := run(c, nil, "exec", id, "redis-cli", "SET", "sample", "value")
			return e == nil && strings.TrimSpace(string(raw)) == "OK", nil
		}); e != nil {
			return e
		}
		raw, e := run(ctx, nil, "inspect", "--type", "container", "--format", redisInspectFormat, id)
		if e != nil {
			return e
		}
		row, e := captureDocument(raw)
		if e != nil || len(list(row["Mounts"])) != 1 {
			return errors.New("missing isolated volume")
		}
		m := object(list(row["Mounts"])[0])
		x := RedisRdbTarget{ComponentID: "redis", ContainerID: id, ImageID: image, ComposeProject: "redis-capture-test", ComposeService: "redis", NetworkMode: "none", VolumeName: m["Name"].(string), SourcePath: m["Source"].(string), ArchiveDirectory: dir}
		facts, e := CaptureRedis(ctx, "cp", x)
		if e != nil {
			return e
		}
		b, e := os.ReadFile(filepath.Join(dir, "cp.redis.rdb"))
		if e != nil || facts["artifact_sha256"] != digest(b) {
			return errors.New("capture hash")
		}
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	verify := func(ctx context.Context, r io.Reader, args ...string) ([]byte, error) {
		b, e := run(ctx, r, args...)
		if e == nil && args[0] == "exec" && args[len(args)-1] == "PING" {
			v, err := run(ctx, nil, "exec", args[1], "redis-cli", "GET", "sample")
			if err != nil || strings.TrimSpace(string(v)) != "value" {
				return nil, errors.New("sample missing")
			}
		}
		return b, e
	}
	if e := restoreRedis(ctx, verify, image, filepath.Join(dir, "cp.redis.rdb")); e != nil {
		t.Fatal(e)
	}
}
