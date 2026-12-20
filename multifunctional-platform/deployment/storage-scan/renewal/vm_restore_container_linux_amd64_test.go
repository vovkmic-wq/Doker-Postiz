package renewal

import (
	"context"
	"errors"
	"io"
	"os"
	"strings"
	"testing"
	"time"
)

func TestRestoreTargetCleanup(t *testing.T) {
	id := strings.Repeat("a", 64)
	for _, mode := range []string{"normal", "lost-run", "changed", "multiple", "leftover", "failed-read"} {
		t.Run(mode, func(t *testing.T) {
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			removed, called := false, false
			run := func(c context.Context, _ io.Reader, args ...string) ([]byte, error) {
				if c.Err() != nil {
					t.Fatal("cleanup cancelled")
				}
				switch args[0] {
				case "run":
					if !strings.Contains(strings.Join(args, " "), "--pull never --network none") {
						t.Fatal("network")
					}
					if mode == "lost-run" {
						return nil, io.EOF
					}
					return []byte(id), nil
				case "ps":
					if removed && mode != "leftover" {
						return nil, nil
					}
					switch mode {
					case "changed":
						return []byte(strings.Repeat("b", 64)), nil
					case "multiple":
						return []byte(id + "\n" + id), nil
					}
					return []byte(id), nil
				case "rm":
					if removed || args[3] != id {
						t.Fatal("foreign cleanup")
					}
					removed = true
					return nil, nil
				}
				return nil, io.EOF
			}
			e := isolatedRestore(ctx, run, "sha256:"+id, "128m", nil, nil, func(string) error {
				called = true
				cancel()
				if mode == "failed-read" {
					return io.EOF
				}
				return nil
			})
			if (e == nil) != (mode == "normal") || called == (mode == "lost-run") || removed != (mode != "changed" && mode != "multiple") {
				t.Fatal(mode, e, called, removed)
			}
			if (mode == "leftover" || !removed) && !errors.Is(e, cleanupUnknown) {
				t.Fatal(e)
			}
		})
	}
}
func TestLocalRestoreOverride(t *testing.T) {
	t.Setenv("DOCKER_CONTEXT", "foreign")
	if _, e := localRestoreDocker(context.Background(), nil, "ps"); !errors.Is(e, unsafeTarget) {
		t.Fatal(e)
	}
}
func TestRedisDisposable(t *testing.T) {
	image := os.Getenv("NEWS_DISPOSABLE_REDIS_IMAGE")
	if image == "" {
		t.Skip("requires disposable local Redis")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	path := t.TempDir() + "/sample.rdb"
	run := localRestoreDocker
	e := isolatedRestore(ctx, run, image, "128m", []string{"--tmpfs", "/data:rw,size=32m"}, []string{"redis-server", "--dir", "/data", "--bind", "127.0.0.1"}, func(id string) error {
		if e := WaitForRestore(ctx, 20*time.Second, func(c context.Context) (bool, error) {
			b, e := run(c, nil, "exec", id, "redis-cli", "SET", "sample", "value")
			return string(b) == "OK\n", e
		}); e != nil {
			return e
		}
		if _, e := run(ctx, nil, "exec", id, "redis-cli", "SAVE"); e != nil {
			return e
		}
		b, e := run(ctx, nil, "exec", id, "cat", "/data/dump.rdb")
		if e != nil {
			return e
		}
		return os.WriteFile(path, b, 0600)
	})
	if e != nil {
		t.Fatal(e)
	}
	verify := func(c context.Context, r io.Reader, args ...string) ([]byte, error) {
		b, e := run(c, r, args...)
		if args[len(args)-1] == "dbsize" {
			v, err := run(c, nil, "exec", args[1], "redis-cli", "GET", "sample")
			if err != nil || string(v) != "value\n" || string(b) != "1\n" {
				t.Fatal("missing value")
			}
		}
		return b, e
	}
	if e := restoreRedis(ctx, verify, image, path); e != nil {
		t.Fatal(e)
	}
}
