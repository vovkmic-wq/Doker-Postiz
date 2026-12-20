package main

import (
	"context"
	"errors"
	"reflect"
	"strings"
	"testing"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
)

type changeRow []any

func (r changeRow) Scan(dest ...any) error {
	if r == nil {
		return pgx.ErrNoRows
	}
	if len(dest) != len(r) {
		return errors.New("bad row")
	}
	for i, v := range r {
		reflect.ValueOf(dest[i]).Elem().Set(reflect.ValueOf(v))
	}
	return nil
}

type changeTx struct {
	pgx.Tx
	t      *testing.T
	rows   []changeRow
	writes []string
	lose   bool
}

func (tx *changeTx) QueryRow(_ context.Context, s string, args ...any) pgx.Row {
	if len(tx.rows) == 0 {
		tx.t.Fatal("unexpected query", s)
	}
	row := tx.rows[0]
	tx.rows = tx.rows[1:]
	return row
}
func (tx *changeTx) Exec(_ context.Context, s string, args ...any) (pgconn.CommandTag, error) {
	for _, key := range []string{"pg_advisory_xact_lock", "request_source_poll_pause", "profile_activation_events", "profile_activation_state", "complete_source_poll_pause"} {
		if strings.Contains(s, key) {
			tx.writes = append(tx.writes, key)
			if key == "profile_activation_state" {
				if args[4] != "[]" && args[4] != `["aa","bb"]` || args[8] != int64(7) {
					tx.t.Fatal("incorrect CAS or sources")
				}
				if tx.lose {
					return pgconn.NewCommandTag("INSERT 0 0"), nil
				}
			}
			return pgconn.NewCommandTag("INSERT 0 1"), nil
		}
	}
	tx.t.Fatal("unexpected write")
	return pgconn.CommandTag{}, nil
}

func TestChangeActivation(t *testing.T) {
	c := activationChange{7, profile, "12345678-1234-1234-1234-123456789abc", "paused", []string{}}
	resume := c
	resume.state = "polling"
	resume.ids = []string{"aa", "bb"}
	cfg := changeRow{[]byte("{}"), profile}
	current := changeRow{int64(7)}
	req := changeRow{c.command, profile, int64(7), actor}
	lock := "pg_advisory_xact_lock"
	request := lock + " request_source_poll_pause"
	write := " profile_activation_events profile_activation_state"
	complete := write + " complete_source_poll_pause"
	prior := changeRow{instance, int64(7), profile, "paused", "hash", []byte(`{"sources":[],"plan_sha256":"hash"}`), actor}
	for _, tc := range []struct {
		name         string
		c            activationChange
		rows         []changeRow
		writes, code string
	}{
		{"pending", c, []changeRow{nil, cfg, current, nil, {true}}, request, ""},
		{"finish", c, []changeRow{nil, cfg, current, req, {false}}, lock + complete, ""},
		{"direct", c, []changeRow{nil, cfg, current, nil, {false}}, request + complete, ""},
		{"other", c, []changeRow{nil, cfg, current, {c.command, profile, int64(7), "other"}}, lock, "PAUSE_ALREADY_PENDING"},
		{"resume", resume, []changeRow{nil, {false}, cfg, current}, lock + write, ""},
		{"blocked", resume, []changeRow{nil, {true}}, lock, "POLL_PAUSE_PENDING"},
		{"profile", c, []changeRow{nil, {[]byte("{}"), "changed"}}, lock, "ACTIVATION_PROFILE_REVISION_CONFLICT"},
		{"changed", c, []changeRow{nil, cfg, {int64(8)}}, lock, "ACTIVATION_REVISION_CONFLICT"},
		{"cas", c, []changeRow{nil, cfg, current, req, {false}}, lock + write, "ACTIVATION_REVISION_CONFLICT"},
		{"replay", c, []changeRow{prior}, lock, ""},
		{"reuse", resume, []changeRow{prior}, lock, "ACTIVATION_COMMAND_ID_REUSED"},
		{"corrupt", c, []changeRow{{instance, int64(7), profile, "paused", "other", prior[5], actor}}, lock, "ACTIVATION_EVENT_CORRUPT"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			tx := &changeTx{t: t, rows: tc.rows, lose: tc.name == "cas"}
			if err := tc.c.validate(); err != nil {
				t.Fatal(err)
			}
			err := tc.c.apply(context.Background(), tx, func([]byte, string, string, string, string, []string) ([]byte, string, error) {
				return []byte("{}"), "hash", nil
			})
			if len(tx.rows) != 0 || strings.Join(tx.writes, " ") != tc.writes || (err == nil) != (tc.code == "") || err != nil && err.Error() != tc.code {
				t.Fatal(tx.writes, err)
			}
		})
	}
	for _, ids := range [][]string{nil, {"aa", "aa"}, {"!"}, make([]string, 101)} {
		if change(context.Background(), nil, 7, profile, c.command, "polling", ids) == nil {
			t.Fatal("invalid activation accepted")
		}
	}
}
