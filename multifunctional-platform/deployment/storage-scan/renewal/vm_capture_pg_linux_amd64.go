package renewal

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"regexp"
	"strconv"
	"syscall"
	"time"
	"unsafe"
)

var (
	pgComponentID    = regexp.MustCompile("^[a-z0-9][a-z0-9-]{0,62}$")
	pgCaptureInvalid = errors.New("STORAGE_CAPTURE_POSTGRES_PLAN_INVALID")
	pgCaptureFailed  = errors.New("STORAGE_CAPTURE_POSTGRES_DUMP_FAILED")
)

// CapturePostgres captures a custom-format database backup or, for nil
// database, the cluster roles without their passwords. The caller holds
// the checkpoint fence across both pg_dump invocations.
func CapturePostgres(ctx context.Context, componentID, containerID, archive string, database *string, timeoutSeconds int) (document, error) {
	return capturePostgres(ctx, componentID, containerID, archive, database, timeoutSeconds, func(ctx context.Context, f *os.File, args ...string) error {
		cmd, e := localRestoreCommand(ctx, nil, args...)
		if e != nil {
			return errors.New("DOCKER_LOCATOR_OVERRIDE_FORBIDDEN")
		}
		cmd.Stdout = f
		if cmd.Run() != nil {
			return pgCaptureFailed
		}
		return nil
	}, PostgresLogicalFingerprint)
}

func capturePostgres(ctx context.Context, componentID, containerID, archive string, database *string, timeoutSeconds int, dump func(context.Context, *os.File, ...string) error, fingerprint func(context.Context, string, string, int) (string, error)) (document, error) {
	if !pgComponentID.MatchString(componentID) || !restoreContainerID.MatchString(containerID) || timeoutSeconds < 1 || timeoutSeconds > 300 || database != nil && !pgDBName.MatchString(*database) {
		return nil, pgCaptureInvalid
	}
	name, kind, header := componentID+".sql", "postgres-roles", "--"
	args := []string{"exec", containerID, "sh", "-ec"}
	if database == nil {
		args = append(args, `exec pg_dumpall -w --roles-only --no-role-passwords -U "${POSTGRES_USER:-postgres}"`, "capture")
	} else {
		name, kind, header = componentID+".dump", "postgres-custom-dump", "PGDMP"
		args = append(args, `exec pg_dump -w --lock-wait-timeout=2000 -Fc -U "${POSTGRES_USER:-postgres}" -- "$1"`, "capture", *database)
	}
	if e := ctx.Err(); e != nil {
		return nil, e
	}
	dir, e := restoreDirectory(archive)
	if e != nil {
		return nil, pgCaptureInvalid
	}
	defer dir.Close()
	d := int(dir.Fd())
	const oPath = 0x200000
	prior, e := syscall.Openat(d, name, oPath|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if e == nil {
		syscall.Close(prior)
		return nil, os.ErrExist
	}
	if e != syscall.ENOENT {
		return nil, pgCaptureFailed
	}

	// Keep even partially written SQL anonymous until all checks pass.
	const tmpfile = 0x410000 // O_TMPFILE on Linux amd64
	fd, e := syscall.Openat(d, ".", tmpfile|syscall.O_RDWR|syscall.O_CLOEXEC, 0600)
	if e != nil {
		return nil, pgCaptureFailed
	}
	f := os.NewFile(uintptr(fd), "anonymous-pg-dump")
	defer f.Close()
	bounded, cancel := context.WithTimeout(ctx, time.Duration(timeoutSeconds)*time.Second)
	e = dump(bounded, f, args...)
	if e == nil {
		e = bounded.Err()
	}
	cancel()
	if e != nil {
		return nil, e
	}
	prefix := make([]byte, len(header))
	if _, e = f.ReadAt(prefix, 0); e != nil || string(prefix) != header {
		return nil, pgBadHeader
	}
	if _, e = f.Seek(0, 0); e != nil {
		return nil, pgCaptureFailed
	}
	h := sha256.New()
	size, e := io.Copy(h, restoreReader{ctx, f})
	if e != nil || f.Sync() != nil {
		return nil, pgCaptureFailed
	}
	facts := document{"component_id": componentID, "artifact": name, "artifact_kind": kind, "byte_length": json.Number(strconv.FormatInt(size, 10)), "artifact_sha256": hex.EncodeToString(h.Sum(nil))}
	if database != nil {
		pin, e := fingerprint(ctx, containerID, *database, timeoutSeconds)
		if e != nil {
			return nil, e
		}
		if !validPin.MatchString(pin) {
			return nil, pgCaptureFailed
		}
		facts["source_fingerprint_sha256"] = pin
	}
	if e = ctx.Err(); e != nil {
		return nil, e
	}
	// Match linkInput's no-replace semantics without loading a dump into RAM.
	from, _ := syscall.BytePtrFromString("/proc/self/fd/" + strconv.Itoa(fd))
	to, _ := syscall.BytePtrFromString(name)
	const follow = 0x400
	_, _, errno := syscall.Syscall6(syscall.SYS_LINKAT, uintptr(d), uintptr(unsafe.Pointer(from)), uintptr(d), uintptr(unsafe.Pointer(to)), follow, 0)
	if errno != 0 {
		return nil, errno
	}
	if dir.Sync() != nil {
		return nil, errors.New("STORAGE_CAPTURE_POSTGRES_SYNC_UNKNOWN")
	}
	return facts, nil
}
