package renewal

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"syscall"
)

var (
	restoreFenceID        = regexp.MustCompile("^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}$")
	restoreArtifactID     = regexp.MustCompile("^[a-zA-Z0-9][a-zA-Z0-9._-]{0,200}$")
	restoreComponents     = [...]string{"hourly-articles", "logs", "media", "state", "uploads", "elastic-repo", "redis", "news-roles", "control-roles", "postiz-roles", "news-0", "control-0", "postiz-0", "postiz-1"}
	restorePinError       = errors.New("STORAGE_RESTORE_CAPTURE_PIN_MISMATCH")
	restoreScopeError     = errors.New("STORAGE_RESTORE_CAPTURE_SCOPE_MISMATCH")
	restoreComponentError = errors.New("STORAGE_RESTORE_COMPONENT_SCOPE_MISMATCH")
	restoreFenceError     = errors.New("STORAGE_RESTORE_CAPTURE_FENCE_MISMATCH")
	restorePathError      = errors.New("STORAGE_RESTORE_ARTIFACT_PATH_INVALID")
	restoreArtifactError  = errors.New("STORAGE_RESTORE_ARTIFACT_MISMATCH")
)

func restoreDirectory(path string) (*os.File, error) {
	if !filepath.IsAbs(path) || filepath.Clean(path) != path || path == "/" {
		return nil, restorePathError
	}
	const flags = syscall.O_RDONLY | syscall.O_NOFOLLOW | syscall.O_DIRECTORY | syscall.O_CLOEXEC
	fd, e := syscall.Open("/", flags, 0)
	if e != nil {
		return nil, restorePathError
	}
	for _, part := range strings.Split(path[1:], "/") {
		next, e := syscall.Openat(fd, part, flags, 0)
		syscall.Close(fd)
		if e != nil {
			return nil, restorePathError
		}
		fd = next
	}
	return os.NewFile(uintptr(fd), path), nil
}

type restoreReader struct {
	ctx context.Context
	r   io.Reader
}

func (r restoreReader) Read(b []byte) (int, error) {
	if e := r.ctx.Err(); e != nil {
		return 0, e
	}
	return r.r.Read(b)
}

// Resolve relative to the pinned directory. Check metadata after reading.
func restoreRead(ctx context.Context, dir int, mid, name, pin string, size int64) ([]byte, error) {
	receipt := name == "capture.json"
	bad := restoreArtifactError
	if receipt {
		bad = restorePinError
	}
	if mid == "" || !validPin.MatchString(pin) {
		return nil, bad
	}
	fd, e := syscall.Openat(dir, name, syscall.O_CLOEXEC|syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK|syscall.O_NOCTTY, 0)
	if e != nil {
		return nil, bad
	}
	f := os.NewFile(uintptr(fd), name)
	defer f.Close()
	var before, after syscall.Stat_t
	if syscall.Fstat(fd, &before) != nil || before.Mode&syscall.S_IFMT != syscall.S_IFREG || before.Nlink != 1 || mount(fd) != mid || before.Size < 0 {
		return nil, bad
	}
	r := restoreReader{ctx, f}
	var data []byte
	if receipt {
		if before.Size > 4<<20 {
			return nil, bad
		}
		data = make([]byte, before.Size)
		if _, e = io.ReadFull(r, data); e != nil || digest(data) != pin {
			return nil, bad
		}
	} else {
		if size < 0 || before.Size != size {
			return nil, bad
		}
		h := sha256.New()
		if _, e = io.CopyN(h, r, size); e != nil || hex.EncodeToString(h.Sum(nil)) != pin {
			return nil, bad
		}
	}
	if syscall.Fstat(fd, &after) != nil || before.Ctim != after.Ctim || before.Mtim != after.Mtim || before.Size != after.Size || after.Nlink != 1 {
		return nil, bad
	}
	return data, nil
}

func readRestoreArtifacts(ctx context.Context, archive, expectedSHA string) (capture document, facts map[string]document, paths map[string]string, err error) {
	if e := ctx.Err(); e != nil {
		return nil, nil, nil, e
	}
	root, e := restoreDirectory(archive)
	if e != nil {
		return nil, nil, nil, e
	}
	defer root.Close()
	fd := int(root.Fd())
	mid := mount(fd)
	var before, after syscall.Stat_t
	if syscall.Fstat(fd, &before) != nil {
		return nil, nil, nil, restorePathError
	}
	raw, e := restoreRead(ctx, fd, mid, "capture.json", expectedSHA, 0)
	if ctx.Err() != nil {
		return nil, nil, nil, ctx.Err()
	}
	if e != nil {
		return nil, nil, nil, e
	}
	c, e := captureDocument(raw)
	if e != nil || c["schema"] != "storage-checkpoint-capture-evidence-v2" || c["state"] != "captured_unsigned" || c["profile"] != "news" || c["instance_id"] != instance || c["checkpoint_id"] != filepath.Base(archive) {
		return nil, nil, nil, restoreScopeError
	}
	rows, checks := list(c["captures"]), list(c["quiescence_checks"])
	if len(rows) != len(restoreComponents) {
		return nil, nil, nil, restoreComponentError
	}
	facts = make(map[string]document)
	for _, value := range rows {
		row := object(value)
		id, _ := row["component_id"].(string)
		envelope := object(row["facts"])
		detail := object(envelope["facts"])
		if detail == nil || facts[id] != nil || detail["component_id"] != nil && detail["component_id"] != id || envelope["facts_sha256"] != nil && envelope["facts_sha256"] != digest(canonical(detail)) {
			return nil, nil, nil, restoreComponentError
		}
		facts[id] = detail
	}
	for _, id := range restoreComponents {
		if facts[id] == nil {
			return nil, nil, nil, restoreComponentError
		}
	}
	fence, _ := c["fence_id"].(string)
	if !restoreFenceID.MatchString(fence) || len(checks) != 2*len(rows) {
		return nil, nil, nil, restoreFenceError
	}
	for i, v := range rows {
		row := object(v)
		for j, phase := range []string{"before", "after"} {
			check := object(checks[2*i+j])
			at, _ := row[[]string{"started_at", "finished_at"}[j]].(string)
			if at == "" || len(check) != 3 || check["component_id"] != row["component_id"] || check["phase"] != phase || check["checked_at"] != at {
				return nil, nil, nil, restoreFenceError
			}
		}
	}
	paths = make(map[string]string)
	used := map[string]bool{"capture.json": true}
	for _, id := range restoreComponents {
		d := facts[id]
		name, _ := d["artifact"].(string)
		pin, _ := d["artifact_sha256"].(string)
		if !restoreArtifactID.MatchString(name) {
			return nil, nil, nil, restorePathError
		}
		if used[name] {
			return nil, nil, nil, restoreArtifactError
		}
		used[name] = true
		length, _ := d["byte_length"].(json.Number)
		size, err := length.Int64()
		if err != nil {
			return nil, nil, nil, restoreArtifactError
		}
		_, e = restoreRead(ctx, fd, mid, name, pin, size)
		if ctx.Err() != nil {
			return nil, nil, nil, ctx.Err()
		}
		if e != nil {
			return nil, nil, nil, e
		}
		paths[id] = filepath.Join(archive, name)
	}
	current, e := restoreDirectory(archive)
	if e != nil {
		return nil, nil, nil, e
	}
	defer current.Close()
	if syscall.Fstat(int(current.Fd()), &after) != nil || before.Dev != after.Dev || before.Ino != after.Ino || before.Ctim != after.Ctim || mount(int(current.Fd())) != mid {
		return nil, nil, nil, restoreArtifactError
	}
	return c, facts, paths, nil
}
