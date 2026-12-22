package main

import (
	"context"
	"encoding/json"
	"errors"
	"math"
	"regexp"
	"slices"
	"strings"

	"github.com/jackc/pgx/v5"
)

var (
	changeRev     = regexp.MustCompile("^sha256:[a-f0-9]{64}$")
	commitUnknown = errors.New("ACTIVATION_COMMIT_UNKNOWN")
)

type activationChange struct {
	expected                 int64
	revision, command, state string
	ids                      []string
}

func (c activationChange) validate() error {
	if !planCommand.MatchString(c.command) {
		return errors.New("ACTIVATION_COMMAND_ID_INVALID")
	}
	invalid := errors.New("ACTIVATION_REQUEST_INVALID")
	if c.expected < 0 || c.expected == math.MaxInt64 || !changeRev.MatchString(c.revision) || len(c.ids) > 100 ||
		(c.state != "paused" && c.state != "polling") || (c.state == "paused") != (len(c.ids) == 0) {
		return invalid
	}
	for i, s := range c.ids {
		if !planSourceID.MatchString(s) || i > 0 && c.ids[i-1] == s {
			return invalid
		}
	}
	return nil
}

// A successful transaction can represent a pending pause or a replay.
// The caller must reread the effective state before proceeding.
func change(ctx context.Context, conn *pgx.Conn, expected int64, revision, command, state string, ids []string) error {
	c := activationChange{expected, revision, strings.ToLower(command), state, append([]string{}, ids...)}
	slices.Sort(c.ids)
	if err := c.validate(); err != nil {
		return err
	}
	var reason error
	err := pgx.BeginFunc(ctx, conn, func(tx pgx.Tx) error {
		reason = c.apply(ctx, tx, compilePlan)
		return reason
	})
	if err != nil && reason == nil {
		return commitUnknown
	}
	return reason
}

func (c activationChange) prior(row pgx.Row) (bool, error) {
	var inst, rev, state, pin, by string
	var expected int64
	var raw []byte
	err := row.Scan(&inst, &expected, &rev, &state, &pin, &raw, &by)
	if errors.Is(err, pgx.ErrNoRows) {
		return false, nil
	}
	if err != nil {
		return false, commitUnknown
	}
	var p struct {
		Sources []struct {
			ID string `json:"source_id"`
		} `json:"sources"`
		Pin string `json:"plan_sha256"`
	}
	if json.Unmarshal(raw, &p) != nil || p.Sources == nil || p.Pin == "" || p.Pin != pin {
		return false, errors.New("ACTIVATION_EVENT_CORRUPT")
	}
	reused := errors.New("ACTIVATION_COMMAND_ID_REUSED")
	if inst != instance || expected != c.expected || rev != c.revision || state != c.state || by != actor || len(c.ids) != len(p.Sources) {
		return false, reused
	}
	for i, s := range p.Sources {
		if s.ID != c.ids[i] {
			return false, reused
		}
	}
	return true, nil
}

func (c activationChange) pause(ctx context.Context, tx pgx.Tx) (bool, error) {
	var cmd, rev, by string
	var expected int64
	err := tx.QueryRow(ctx, `SELECT command_id::text,expected_profile_revision,expected_activation_revision,actor
 FROM editorial_control.source_poll_pause_requests WHERE instance_id=$1 AND state='pending' ORDER BY created_at LIMIT 1`, instance).Scan(&cmd, &rev, &expected, &by)
	if errors.Is(err, pgx.ErrNoRows) {
		_, err = tx.Exec(ctx, `SELECT editorial_control.request_source_poll_pause(pg_catalog.gen_random_uuid(),$1::text::uuid,$2,$3,$4,$5)`, c.command, instance, c.revision, c.expected, actor)
	} else if err == nil && (cmd != c.command || rev != c.revision || expected != c.expected || by != actor) {
		return false, errors.New("PAUSE_ALREADY_PENDING")
	}
	if err != nil {
		return false, commitUnknown
	}
	var active bool
	if tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM editorial_control.source_poll_leases WHERE instance_id=$1 AND state='active')`, instance).Scan(&active) != nil {
		return false, commitUnknown
	}
	return active, nil
}

type changeCompiler func([]byte, string, string, string, string, []string) ([]byte, string, error)

func (c activationChange) apply(ctx context.Context, tx pgx.Tx, compile changeCompiler) error {
	if _, err := tx.Exec(ctx, "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", instance); err != nil {
		return commitUnknown
	}
	prior, err := c.prior(tx.QueryRow(ctx, `SELECT instance_id,expected_activation_revision,profile_revision,state,plan_sha256,plan,actor
 FROM editorial_control.profile_activation_events WHERE command_id=$1::text::uuid`, c.command))
	if err != nil || prior {
		return err
	}
	if c.state == "polling" {
		var pending bool
		if tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM editorial_control.source_poll_pause_requests WHERE instance_id=$1 AND state='pending')`, instance).Scan(&pending) != nil {
			return commitUnknown
		}
		if pending {
			return errors.New("POLL_PAUSE_PENDING")
		}
	}
	var config []byte
	var rev string
	err = tx.QueryRow(ctx, `SELECT r.config, i.current_revision FROM editorial_control.instances i
 JOIN editorial_control.profile_revisions r USING(instance_id)
 WHERE i.instance_id=$1 AND r.revision=i.current_revision FOR UPDATE OF i`, instance).Scan(&config, &rev)
	if errors.Is(err, pgx.ErrNoRows) {
		return errors.New("INSTANCE_UNKNOWN")
	}
	if err != nil {
		return commitUnknown
	}
	if rev != c.revision {
		return errors.New("ACTIVATION_PROFILE_REVISION_CONFLICT")
	}
	plan, pin, err := compile(config, rev, c.command, actor, c.state, c.ids)
	if err != nil {
		return err
	}
	var actual int64
	err = tx.QueryRow(ctx, `SELECT activation_revision FROM editorial_control.profile_activation_state WHERE instance_id=$1 FOR UPDATE`, instance).Scan(&actual)
	if err != nil && !errors.Is(err, pgx.ErrNoRows) {
		return commitUnknown
	}
	conflict := errors.New("ACTIVATION_REVISION_CONFLICT")
	if actual != c.expected {
		return conflict
	}
	if c.state == "paused" {
		pending, err := c.pause(ctx, tx)
		if err != nil || pending {
			return err
		}
	}
	next := actual + 1
	if _, err = tx.Exec(ctx, `INSERT INTO editorial_control.profile_activation_events
 (command_id, instance_id, expected_activation_revision,resulting_activation_revision, profile_revision,state,plan_sha256,plan,actor)
 VALUES ($1::text::uuid,$2,$3,$4,$5,$6,$7,$8::jsonb,$9)`, c.command, instance, actual, next, rev, c.state, pin, string(plan), actor); err != nil {
		return commitUnknown
	}
	ids, _ := json.Marshal(c.ids)
	tag, err := tx.Exec(ctx, `INSERT INTO editorial_control.profile_activation_state
 (instance_id,activation_revision,profile_revision,state,source_ids,plan_sha256,actor,command_id)
 VALUES ($1,$2,$3,$4,$5::jsonb,$6,$7,$8::text::uuid)
 ON CONFLICT(instance_id) DO UPDATE SET
 activation_revision=EXCLUDED.activation_revision,profile_revision=EXCLUDED.profile_revision,
 state=EXCLUDED.state,source_ids=EXCLUDED.source_ids,plan_sha256=EXCLUDED.plan_sha256,
 actor=EXCLUDED.actor,command_id=EXCLUDED.command_id,updated_at=now()
 WHERE editorial_control.profile_activation_state.activation_revision=$9`, instance, next, rev, c.state, string(ids), pin, actor, c.command, actual)
	if err != nil {
		return commitUnknown
	}
	if tag.RowsAffected() != 1 {
		return conflict
	}
	if c.state == "paused" {
		if _, err = tx.Exec(ctx, `SELECT editorial_control.complete_source_poll_pause(pg_catalog.gen_random_uuid(),$1::text::uuid,$2,$3)`, c.command, instance, next); err != nil {
			return commitUnknown
		}
	}
	return nil
}
