package renewal

import (
	"bytes"
	"context"
	"errors"
	"io"
	"os"
	"strings"
	"time"
)

type pgRestoreItem struct{ Database, Path, Fingerprint string }

const restoreRestrict = "--restrict-key=VM113CheckpointFingerprintV1"

// Close both readers even when comparison stops at the source digest.
// A failed producer must never look like a clean EOF.
func compareSQLStreams(parent context.Context, archive io.Reader, cid, admin, scratch string, item pgRestoreItem) error {
	ctx, cancel := context.WithTimeout(parent, 180*time.Second)
	defer cancel()
	source, e := localRestoreCommand(ctx, archive, "exec", "-i", cid, "pg_restore", "--create", restoreRestrict, "-f", "-")
	if e != nil {
		return e
	}
	actual, e := localRestoreCommand(ctx, nil, "exec", cid, "pg_dump", "--create", restoreRestrict, "-U", admin, "--", item.Database)
	if e != nil {
		return e
	}
	a, w := io.Pipe()
	b, v := io.Pipe()
	source.Stdout = w
	actual.Stdout = v
	done := make(chan struct{}, 2)
	go func() { w.CloseWithError(source.Run()); done <- struct{}{} }()
	go func() { v.CloseWithError(actual.Run()); done <- struct{}{} }()
	_, e = VerifyPostgresLogicalRestore(a, b, item.Fingerprint, scratch)
	cancel()
	a.Close()
	b.Close()
	<-done
	<-done
	return e
}
func restorePG(ctx context.Context, image, admin, scratch string, roles []byte, items []pgRestoreItem) error {
	if len(items) < 1 || len(items) > 2 {
		return unsafeTarget
	}
	for i, item := range items {
		if !enginePGName.MatchString(item.Database) || item.Database == "postgres" || item.Database == "template0" || item.Database == "template1" || i > 0 && item.Database == items[0].Database || !shaPattern.MatchString(item.Fingerprint) {
			return unsafeTarget
		}
	}
	bootstrap, e := restoreRoleBootstrap(roles, admin)
	if e != nil {
		return e
	}
	flags := []string{"--tmpfs", "/var/lib/postgresql/data:rw,size=768m", "-e", "POSTGRES_DB=postgres", "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", "POSTGRES_USER=" + admin}
	run := localRestoreDocker
	return isolatedRestore(ctx, run, image, "1024m", flags, []string{"postgres", "-c", "listen_addresses="}, func(cid string) error {
		if e := WaitForRestore(ctx, time.Minute, func(c context.Context) (bool, error) {
			_, e := run(c, nil, "exec", cid, "sh", "-ec", `test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U "$POSTGRES_USER" -d postgres`)
			return e == nil, e
		}); e != nil {
			return e
		}
		if _, e := run(ctx, bytes.NewReader(bootstrap), "exec", "-i", cid, "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-U", admin, "-d", "postgres"); e != nil {
			return e
		}
		actual, e := run(ctx, nil, "exec", cid, "pg_dumpall", "--roles-only", "--no-role-passwords", "-U", admin)
		if e != nil || !sameRestoredRoles(roles, actual) {
			return errors.New("STORAGE_RESTORE_POSTGRES_ROLES_MISMATCH")
		}
		for _, item := range items {
			if e := restorePGItem(ctx, cid, admin, scratch, item); e != nil {
				return e
			}
		}
		return nil
	})
}
func restorePGItem(ctx context.Context, cid, admin, scratch string, item pgRestoreItem) error {
	if !strings.HasPrefix(item.Path, "/") {
		return unsafeTarget
	}
	file, e := os.Open(item.Path)
	if e != nil {
		return unsafeTarget
	}
	defer file.Close()
	st, e := file.Stat()
	if e != nil || !st.Mode().IsRegular() {
		return unsafeTarget
	}
	if _, e := localRestoreDocker(ctx, file, "exec", "-i", cid, "pg_restore", "--create", "--exit-on-error", "-U", admin, "-d", "postgres"); e != nil {
		return e
	}
	if _, e := file.Seek(0, 0); e != nil {
		return unsafeTarget
	}
	return compareSQLStreams(ctx, file, cid, admin, scratch, item)
}
