package renewal

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"io"
	"os"
	"os/exec"
	"regexp"
	"strings"
	"time"
)

type restoreDocker func(context.Context, io.Reader, ...string) ([]byte, error)

var restoreContainerID = regexp.MustCompile("^[a-f0-9]{64}$")
var unsafeTarget = errors.New("STORAGE_RESTORE_TARGET_INVALID")
var cleanupUnknown = errors.New("STORAGE_RESTORE_CONTAINER_CLEANUP_UNVERIFIED")

func localRestoreCommand(ctx context.Context, in io.Reader, args ...string) (*exec.Cmd, error) {
	for _, key := range []string{"DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"} {
		if os.Getenv(key) != "" {
			return nil, unsafeTarget
		}
	}
	if len(args) == 0 || strings.HasPrefix(args[0], "-") {
		return nil, unsafeTarget
	}
	cmd := exec.CommandContext(ctx, "/usr/bin/docker", append([]string{"--host=unix:///var/run/docker.sock"}, args...)...)
	cmd.Env = []string{"PATH=/usr/bin:/bin", "HOME=/nonexistent"}
	cmd.Stdin = in
	return cmd, nil
}
func localRestoreDocker(ctx context.Context, in io.Reader, args ...string) ([]byte, error) {
	ctx, cancel := context.WithTimeout(ctx, 180*time.Second)
	defer cancel()
	cmd, e := localRestoreCommand(ctx, in, args...)
	if e != nil {
		return nil, e
	}
	if args[0] == "logs" {
		return cmd.CombinedOutput()
	}
	cmd.Stderr = io.Discard
	return cmd.Output()
}

func isolatedRestore(ctx context.Context, run restoreDocker, image, memory string, flags, command []string, fn func(string) error) (err error) {
	if !strings.HasPrefix(image, "sha256:") || !restoreContainerID.MatchString(strings.TrimPrefix(image, "sha256:")) {
		return unsafeTarget
	}
	var nonce [16]byte
	if _, e := rand.Read(nonce[:]); e != nil {
		return unsafeTarget
	}
	name := "news-checkpoint-restore-" + hex.EncodeToString(nonce[:])
	label := "local.codex.news-checkpoint=" + name
	args := []string{"run", "--rm", "--pull", "never", "--network", "none", "--memory", memory, "--memory-swap", memory, "--security-opt", "no-new-privileges", "--name", name, "--label", label, "-d"}
	args = append(args, flags...)
	args = append(args, image)
	var cid string
	defer func() {
		cleanup, cancel := context.WithTimeout(context.WithoutCancel(ctx), 45*time.Second)
		defer cancel()
		lookup := func() (string, error) {
			b, e := run(cleanup, nil, "ps", "-aq", "--no-trunc", "--filter", "label="+label, "--filter", "name=^/"+name+"$")
			id := strings.TrimSpace(string(b))
			if e != nil || id != "" && (!restoreContainerID.MatchString(id) || cid != "" && id != cid) {
				return "", cleanupUnknown
			}
			return id, nil
		}
		id, e := lookup()
		if e == nil && id != "" {
			if _, e = run(cleanup, nil, "rm", "-f", "-v", id); e == nil {
				id, e = lookup()
			}
		}
		if e != nil || id != "" {
			err = errors.Join(err, cleanupUnknown)
		}
	}()
	out, e := run(ctx, nil, append(args, command...)...)
	if e != nil {
		return e
	}
	id := strings.TrimSpace(string(out))
	if !restoreContainerID.MatchString(id) {
		return unsafeTarget
	}
	cid = id
	return fn(cid)
}
