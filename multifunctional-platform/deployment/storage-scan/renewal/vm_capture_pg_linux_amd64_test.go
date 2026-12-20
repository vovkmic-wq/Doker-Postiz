package renewal

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestCapturePostgres(t *testing.T) {
	for _, mode := range []string{"database", "roles", "exit", "bad_header", "bad_pin", "fingerprint", "conflict", "race", "symlink", "cancel", "override", "bad_id", "bad_db", "timeout", "bad_name"} {
		t.Run(mode, func(t *testing.T) {
			dir := t.TempDir()
			id, db, component, timeout := strings.Repeat("a", 64), "test_db", "news-0", 30
			database := &db
			name, data := "news-0.dump", "PGDMPdump"
			if mode == "roles" {
				database = nil
				component = "news-roles"
				name, data = "news-roles.sql", "-- roles"
			}
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			path := filepath.Join(dir, name)
			addExisting := func() {
				if e := os.WriteFile(path, []byte("original"), 0600); e != nil {
					t.Fatal(e)
				}
			}
			switch mode {
			case "bad_id":
				id = "bad"
			case "bad_name":
				component = "../bad"
			case "timeout":
				timeout = 301
			case "bad_db":
				db = "-d"
			case "symlink":
				if e := os.Symlink("missing", path); e != nil {
					t.Fatal(e)
				}
			case "bad_header":
				data = "bad"
			case "conflict":
				addExisting()
			case "override":
				t.Setenv("DOCKER_CONTEXT", "blocked")
				if _, e := CapturePostgres(ctx, component, id, dir, database, timeout); e == nil || e.Error() != "DOCKER_LOCATOR_OVERRIDE_FORBIDDEN" {
					t.Fatal(e)
				}
				return
			}
			counts := 0
			dump := func(ctx context.Context, f *os.File, args ...string) error {
				counts++
				if _, ok := ctx.Deadline(); !ok {
					t.Fatal("missing deadline")
				}
				if args[0] != "exec" || args[1] != id || args[2] != "sh" || args[3] != "-ec" || args[5] != "capture" {
					t.Fatal(args)
				}
				if database == nil {
					if len(args) != 6 || args[4] != `exec pg_dumpall -w --roles-only --no-role-passwords -U "${POSTGRES_USER:-postgres}"` {
						t.Fatal(args)
					}
				} else if len(args) != 7 || args[6] != db || args[4] != `exec pg_dump -w --lock-wait-timeout=2000 -Fc -U "${POSTGRES_USER:-postgres}" -- "$1"` {
					t.Fatal(args)
				}
				if _, e := f.WriteString(data); e != nil {
					return e
				}
				if mode == "exit" {
					return pgCaptureFailed
				}
				if mode == "cancel" {
					cancel()
				}
				return nil
			}
			fingerprint := func(_ context.Context, c, d string, n int) (string, error) {
				counts++
				if c != id || d != db || n != timeout {
					t.Fatal("fingerprint args")
				}
				if mode == "race" {
					addExisting()
				}
				if mode == "bad_pin" {
					return "bad", nil
				}
				if mode == "fingerprint" {
					return "", pgCaptureFailed
				}
				return digest(nil), nil
			}
			facts, e := capturePostgres(ctx, component, id, dir, database, timeout, dump, fingerprint)
			if mode == "database" || mode == "roles" {
				if e != nil || facts["component_id"] != component || facts["artifact"] != name || number(facts["byte_length"]) != int64(len(data)) || facts["artifact_sha256"] != digest([]byte(data)) {
					t.Fatal(e, facts)
				}
				st, e := os.Stat(path)
				if e != nil || st.Mode().Perm() != 0600 {
					t.Fatal("wrong file mode")
				}
				if database == nil {
					if counts != 1 || len(facts) != 5 || facts["artifact_kind"] != "postgres-roles" {
						t.Fatal(facts)
					}
				} else if counts != 2 || len(facts) != 6 || facts["source_fingerprint_sha256"] != digest(nil) || facts["artifact_kind"] != "postgres-custom-dump" {
					t.Fatal(facts)
				}
				return
			}
			if e == nil || facts != nil {
				t.Fatal("unexpected success")
			}
			switch mode {
			case "bad_name", "bad_db", "bad_id", "timeout":
				if !errors.Is(e, pgCaptureInvalid) || counts != 0 {
					t.Fatal(e)
				}
			case "conflict", "race":
				b, e := os.ReadFile(path)
				if e != nil || string(b) != "original" || mode == "conflict" && counts != 0 {
					t.Fatal("overwritten")
				}
			case "symlink":
				if _, e := os.Readlink(path); e != nil || counts != 0 {
					t.Fatal("replaced link")
				}
			default:
				if entries, e := os.ReadDir(dir); e != nil || len(entries) != 0 {
					t.Fatal("partial artifact")
				}
			}
		})
	}
}

func TestCapturePostgresDisposable(t *testing.T) {
	image := os.Getenv("NEWS_DISPOSABLE_PG_IMAGE")
	if image == "" {
		t.Skip("requires disposable postgres image")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	dir := t.TempDir()
	db := "test_capture"
	var roles []byte
	var item pgRestoreItem
	run := localRestoreDocker
	err := isolatedRestore(ctx, run, image, "1024m", []string{"--tmpfs", "/var/lib/postgresql/data:rw,size=768m", "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", "POSTGRES_DB=" + db}, []string{"postgres", "-c", "listen_addresses="}, func(cid string) error {
		if e := WaitForRestore(ctx, time.Minute, func(c context.Context) (bool, error) {
			_, e := run(c, nil, "exec", cid, "sh", "-ec", `test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U postgres`)
			return e == nil, e
		}); e != nil {
			return e
		}
		if _, e := run(ctx, nil, "exec", cid, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", db, "-c", "create role test_reader; create table messages as select generate_series(1,1000) as id; grant select on messages to test_reader;"); e != nil {
			return e
		}
		for _, part := range []struct {
			id       string
			database *string
		}{{"news-roles", nil}, {"news-0", &db}} {
			facts, e := CapturePostgres(ctx, part.id, cid, dir, part.database, 30)
			if e != nil {
				return e
			}
			path := filepath.Join(dir, facts["artifact"].(string))
			b, e := os.ReadFile(path)
			if e != nil || digest(b) != facts["artifact_sha256"] || int64(len(b)) != number(facts["byte_length"]) {
				return errors.New("bad artifact")
			}
			if part.database == nil {
				roles = b
			} else {
				item = pgRestoreItem{db, path, facts["source_fingerprint_sha256"].(string)}
			}
		}
		return nil
	})
	if err != nil {
		t.Fatal("capture", err)
	}
	if e := restorePG(ctx, image, "postgres", dir, roles, []pgRestoreItem{item}); e != nil {
		t.Fatal("restore", e)
	}
}
