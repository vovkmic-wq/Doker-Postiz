package renewal

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"
	"slices"
	"strings"
	"testing"
	"time"
)

// Only run against an explicitly supplied active replica. This test never
// stops a writer and a quiet server is not evidence of the negative case.
func TestQuietActiveReaders(t *testing.T) {
	raw := os.Getenv("NEWS_TEST_ACTIVE_PG_PINS")
	if raw == "" {
		t.Skip("requires explicit live read-only target pins")
	}
	var pins []PGQuietPin
	if json.Unmarshal([]byte(raw), &pins) != nil {
		t.Fatal("invalid pins")
	}
	err := postgresQuiet(t.Context(), pins, localRestoreDocker)
	if err == nil || err.Error() != "CLIENT_SESSIONS_PRESENT" {
		t.Fatal("expected client guard", err)
	}
}

func quietFixture() []PGQuietPin {
	return []PGQuietPin{
		{"news-1", digest([]byte("news")), "editor", "news", "123"},
		{"control_2", digest([]byte("control")), "_ctl", "Control$", "456"},
		{"postiz.db", digest([]byte("postiz")), "owner", "postiz", "789"},
	}
}

func TestPGQuietScope(t *testing.T) {
	run := func(context.Context, io.Reader, ...string) ([]byte, error) {
		t.Fatal("command issued before pin validation")
		return nil, nil
	}
	for _, mode := range []string{"count", "duplicate", "alias", "aliasdup", "id", "role", "db", "system", "zero", "nil", "cancel"} {
		pins := quietFixture()
		c, cancel := context.WithCancel(context.Background())
		r := run
		switch mode {
		case "count":
			pins = pins[:2]
		case "duplicate":
			pins[2].ContainerID = pins[1].ContainerID
		case "alias":
			pins[2].Alias = "--help"
		case "aliasdup":
			pins[2].Alias = pins[0].Alias
		case "id":
			pins[2].ContainerID = "bad"
		case "role":
			pins[2].User = "x!"
		case "db":
			pins[2].DB = "a=b"
		case "system":
			pins[2].SystemIdentifier = "-2"
		case "zero":
			pins[2].SystemIdentifier = "000"
		case "nil":
			r = nil
		case "cancel":
			cancel()
		}
		e := postgresQuiet(c, pins, r)
		cancel()
		if e == nil {
			t.Fatal(mode)
		}
	}
}

func TestPGQuietProbe(t *testing.T) {
	// SHA of _AGGREGATE_SQL in e8/postgres_quiescence_probe.py.
	if digest([]byte(quietSQL)) != "f45746231bea0487c322a7c8f63c6fa508cb9408eb4fcb84c3865154347d220a" {
		t.Fatal("unexpected SQL")
	}
	const unavailable = "DATABASE_PROBE_UNAVAILABLE"
	const invalid = "DATABASE_PROBE_IDENTITY_INVALID"
	for mode, want := range map[string]string{
		"ok": "", "before": "DATABASE_CONTAINER_ID_MISMATCH", "after": "DATABASE_CONTAINER_ID_CHANGED",
		"inspect": unavailable, "failure": unavailable, "extra": unavailable, "duplicate": unavailable, "oversize": unavailable, "lines": unavailable,
		"role": invalid, "db": invalid, "pid": invalid, "system": invalid, "stats": invalid, "readonly": invalid, "negative": invalid, "bool": invalid, "float": invalid,
		"clients": "CLIENT_SESSIONS_PRESENT", "prepared": "PREPARED_TRANSACTIONS_PRESENT", "both": "CLIENT_SESSIONS_PRESENT",
	} {
		t.Run(mode, func(t *testing.T) {
			pins := quietFixture()
			calls := 0
			run := func(ctx context.Context, in io.Reader, args ...string) ([]byte, error) {
				deadline, ok := ctx.Deadline()
				if !ok || time.Until(deadline) > 10*time.Second || in != nil || calls >= 9 {
					t.Fatal("command bounds")
				}
				phase := calls % 3
				idx := calls / 3
				p := pins[idx]
				calls++
				if phase != 1 {
					if !slices.Equal(args, []string{"inspect", "--format={{.Id}}", p.Alias}) {
						t.Fatal("inspect scope")
					}
					if mode == "inspect" {
						return nil, errors.New("private output")
					}
					if idx == 1 && (mode == "before" && phase == 0 || mode == "after" && phase == 2) {
						return []byte(pins[0].ContainerID), nil
					}
					return []byte(p.ContainerID + "\n"), nil
				}
				if !slices.Equal(args, []string{"exec", p.ContainerID, "psql", "--host=/var/run/postgresql", "--no-password", "--no-psqlrc", "--quiet", "--tuples-only", "--no-align", "--set=ON_ERROR_STOP=1", "--username=" + p.User, "--dbname=" + p.DB, "--command=" + quietSQL}) {
					t.Fatal("exec scope")
				}
				d := document{"role": p.User, "database": p.DB, "system_identifier": p.SystemIdentifier, "backend_pid": 55, "stats_visible": true, "transaction_read_only": "on", "client_session_count": 0, "prepared_transaction_count": 0}
				if idx == 1 {
					switch mode {
					case "failure":
						return nil, errors.New("private output")
					case "extra":
						d["extra"] = true
					case "duplicate":
						return append([]byte(`{"role":"u",`), canonical(d)[1:]...), nil
					case "lines":
						return append(canonical(d), '\n', '\n'), nil
					case "oversize":
						return []byte(strings.Repeat(" ", 16385)), nil
					case "role":
						d["role"] = "someone"
					case "db":
						d["database"] = "another"
					case "pid":
						d["backend_pid"] = 0
					case "system":
						d["system_identifier"] = 456
					case "stats":
						d["stats_visible"] = false
					case "readonly":
						d["transaction_read_only"] = "off"
					case "negative":
						d["prepared_transaction_count"] = -1
					case "bool":
						d["client_session_count"] = false
					case "float":
						d["client_session_count"] = 0.5
					case "clients":
						d["client_session_count"] = 1
					case "prepared":
						d["prepared_transaction_count"] = 1
					case "both":
						d["client_session_count"] = 1
						d["prepared_transaction_count"] = 1
					}
				}
				return append(canonical(d), '\r', '\n'), nil
			}
			err := postgresQuiet(context.Background(), pins, run)
			if (err == nil) != (want == "") || err != nil && err.Error() != want {
				t.Fatal(err)
			}
			if (mode == "ok" || mode == "both" || mode == "clients" || mode == "prepared") && calls != 9 {
				t.Fatal("incomplete probe")
			}
		})
	}
}
