package renewal

import (
	"bytes"
	"context"
	"errors"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

func restoreRedis(ctx context.Context, run restoreDocker, image, path string) error {
	resolved, e := filepath.EvalSymlinks(path)
	if e != nil || resolved != path || !filepath.IsAbs(path) || strings.ContainsAny(path, ",\n\r\"") {
		return unsafeTarget
	}
	info, e := os.Stat(path)
	if e != nil || !info.Mode().IsRegular() || info.Size() == 0 {
		return unsafeTarget
	}
	flags := []string{"--read-only", "--tmpfs", "/data:rw,size=32m", "--entrypoint", "sh", "--mount", "type=bind,src=" + path + ",dst=/in.rdb,readonly"}
	command := []string{"-ec", `cp /in.rdb /data/dump.rdb && exec redis-server --dir /data --save "" --appendonly no --bind 127.0.0.1`}
	return isolatedRestore(ctx, run, image, "128m", flags, command, func(id string) error {
		if e := WaitForRestore(ctx, time.Minute, func(c context.Context) (bool, error) {
			b, e := run(c, nil, "logs", id)
			return bytes.Contains(b, []byte("DB loaded from disk")), e
		}); e != nil {
			return e
		}
		bad := errors.New("STORAGE_RESTORE_REDIS_READBACK_FAILED")
		ping, e := run(ctx, nil, "exec", id, "redis-cli", "PING")
		if e != nil || strings.TrimSpace(string(ping)) != "PONG" {
			return bad
		}
		size, e := run(ctx, nil, "exec", id, "redis-cli", "dbsize")
		if e != nil {
			return bad
		}
		if _, e = strconv.ParseUint(strings.TrimSpace(string(size)), 10, 64); e != nil {
			return bad
		}
		return nil
	})
}
