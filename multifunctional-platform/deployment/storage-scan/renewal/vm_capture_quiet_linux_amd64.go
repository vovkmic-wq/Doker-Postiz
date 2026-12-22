package renewal

import (
	"context"
	"encoding/json"
	"errors"
	"regexp"
	"strings"
	"time"
)

// PGQuietPin comes from the independent VM binding, never from probe output.
type PGQuietPin struct {
	Alias, ContainerID, User, DB, SystemIdentifier string
}

var quietSQLName = regexp.MustCompile("^[a-zA-Z_][a-zA-Z0-9_$]{0,62}$")
var quietSystemID = regexp.MustCompile("^0*[1-9][0-9]*$")
var quietUnavailable = errors.New("DATABASE_PROBE_UNAVAILABLE")

const quietSQL = `BEGIN READ ONLY;
SELECT json_build_object(
  'role', current_user,
  'database', current_database(),
  'backend_pid', pg_backend_pid(),
  'system_identifier', (pg_control_system()).system_identifier::text,
  'stats_visible', (pg_has_role(current_user, 'pg_read_all_stats', 'MEMBER')
                    OR pg_has_role(current_user, 'pg_monitor', 'MEMBER')),
  'transaction_read_only', current_setting('transaction_read_only'),
  'client_session_count', (SELECT count(*) FROM pg_catalog.pg_stat_activity
                           WHERE backend_type = 'client backend' AND pid <> pg_backend_pid()),
  'prepared_transaction_count', (SELECT count(*) FROM pg_catalog.pg_prepared_xacts)
)::text;
COMMIT;`

func postgresQuiet(ctx context.Context, pins []PGQuietPin, run restoreDocker) error {
	invalid := errors.New("POSTGRES_QUIESCENCE_TARGETS_INVALID")
	if len(pins) != 3 || run == nil {
		return invalid
	}
	ids, aliases := map[string]bool{}, map[string]bool{}
	for _, p := range pins {
		if !vmRecoveryArtifact.MatchString(p.Alias) || !shaPattern.MatchString(p.ContainerID) || !quietSQLName.MatchString(p.User) || !quietSQLName.MatchString(p.DB) || !quietSystemID.MatchString(p.SystemIdentifier) || ids[p.ContainerID] || aliases[p.Alias] {
			return invalid
		}
		ids[p.ContainerID] = true
		aliases[p.Alias] = true
	}
	invoke := func(args ...string) (string, error) {
		c, cancel := context.WithTimeout(ctx, 10*time.Second)
		defer cancel()
		if c.Err() != nil {
			return "", quietUnavailable
		}
		raw, e := run(c, nil, args...)
		if e != nil || c.Err() != nil || len(raw) > 16<<10 {
			return "", quietUnavailable
		}
		return string(raw), nil
	}
	identity := func(p PGQuietPin, code string) error {
		raw, e := invoke("inspect", "--format={{.Id}}", p.Alias)
		id := strings.TrimSpace(raw)
		if e != nil || !shaPattern.MatchString(id) {
			return quietUnavailable
		}
		if id != p.ContainerID {
			return errors.New(code)
		}
		return nil
	}
	// Accumulate presence, not the sum: counts from three servers cannot wrap.
	var clients, prepared bool
	for _, p := range pins {
		if e := identity(p, "DATABASE_CONTAINER_ID_MISMATCH"); e != nil {
			return e
		}
		raw, e := invoke("exec", p.ContainerID, "psql", "--host=/var/run/postgresql", "--no-password", "--no-psqlrc", "--quiet",
			"--tuples-only", "--no-align", "--set=ON_ERROR_STOP=1", "--username="+p.User, "--dbname="+p.DB, "--command="+quietSQL)
		if e != nil {
			return e
		}
		line := strings.TrimSuffix(strings.TrimSuffix(raw, "\n"), "\r")
		if strings.ContainsAny(line, "\r\n") {
			return quietUnavailable
		}
		row, e := captureDocument([]byte(line))
		if e != nil || len(row) != 8 {
			return quietUnavailable
		}
		clientN, _ := row["client_session_count"].(json.Number)
		preparedN, _ := row["prepared_transaction_count"].(json.Number)
		n, ce := clientN.Int64()
		m, pe := preparedN.Int64()
		if row["role"] != p.User || row["database"] != p.DB || number(row["backend_pid"]) <= 0 ||
			row["system_identifier"] != p.SystemIdentifier || row["stats_visible"] != true || row["transaction_read_only"] != "on" ||
			ce != nil || pe != nil || n < 0 || m < 0 {
			return errors.New("DATABASE_PROBE_IDENTITY_INVALID")
		}
		clients = clients || n > 0
		prepared = prepared || m > 0
		if e := identity(p, "DATABASE_CONTAINER_ID_CHANGED"); e != nil {
			return e
		}
	}
	if clients {
		return errors.New("CLIENT_SESSIONS_PRESENT")
	}
	if prepared {
		return errors.New("PREPARED_TRANSACTIONS_PRESENT")
	}
	return nil
}
