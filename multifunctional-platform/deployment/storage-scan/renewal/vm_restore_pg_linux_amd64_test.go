package renewal

import (
	"context"
	"errors"
	"os"
	"strings"
	"testing"
	"time"
)

func TestPGDisposableRestore(t *testing.T) {
	image := os.Getenv("NEWS_DISPOSABLE_PG_IMAGE")
	if image == "" {
		t.Skip("requires disposable postgres image")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	dir := t.TempDir()
	var roles []byte
	var items []pgRestoreItem
	run := localRestoreDocker
	e := isolatedRestore(ctx, run, image, "1024m", []string{"--tmpfs", "/var/lib/postgresql/data:rw,size=768m", "-e", "POSTGRES_HOST_AUTH_METHOD=trust"}, []string{"postgres", "-c", "listen_addresses="}, func(cid string) error {
		if e := WaitForRestore(ctx, time.Minute, func(c context.Context) (bool, error) {
			_, e := run(c, nil, "exec", cid, "sh", "-ec", `test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U postgres`)
			return e == nil, e
		}); e != nil {
			return e
		}
		_, e := run(ctx, nil, "exec", cid, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-c", "CREATE ROLE test_reader")
		if e != nil {
			return e
		}
		roles, e = run(ctx, nil, "exec", cid, "pg_dumpall", "--roles-only", "--no-role-passwords", "-U", "postgres")
		if e != nil {
			return e
		}
		for _, db := range []string{"test_news", "test_aux"} {
			if _, e = run(ctx, nil, "exec", cid, "createdb", "-U", "postgres", db); e != nil {
				return e
			}
			if _, e = run(ctx, nil, "exec", cid, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", db, "-c", "create table messages(id integer primary key, title text); insert into messages select i, repeat('пример', 5) from generate_series(1,10000) i; grant select on messages to test_reader;"); e != nil {
				return e
			}
			pin, e := PostgresLogicalFingerprint(ctx, cid, db, 60)
			if e != nil {
				return e
			}
			b, e := run(ctx, nil, "exec", cid, "pg_dump", "-Fc", "-U", "postgres", db)
			if e != nil {
				return e
			}
			path := dir + "/" + db
			if e = os.WriteFile(path, b, 0600); e != nil {
				return e
			}
			items = append(items, pgRestoreItem{db, path, pin})
		}
		return nil
	})
	if e != nil {
		t.Fatal("capture", e)
	}
	if e = restorePG(ctx, image, "postgres", dir, roles, items); e != nil {
		t.Fatal("restore", e)
	}
	items[0].Fingerprint = strings.Repeat("0", 64)
	if e = restorePG(ctx, image, "postgres", dir, roles, items); !errors.Is(e, pgSourceMismatch) {
		t.Fatal("wrong pin", e)
	}
	files, e := os.ReadDir(dir)
	if e != nil || len(files) != 2 {
		t.Fatal("scratch cleanup")
	}
}
