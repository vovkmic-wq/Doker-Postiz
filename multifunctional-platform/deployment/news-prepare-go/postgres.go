package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	_ "github.com/jackc/pgx/v5/stdlib"
	"regexp"
)

// WithLeader acquires a fresh backend per lease. A lease is never recovered in-place.
func WithLeader(ctx context.Context, db *sql.DB, work func(*Leader) error) error {
	l, e := Acquire(ctx, db)
	if e != nil {
		return e
	}
	defer l.Close()
	if e = l.Check(ctx); e != nil {
		return e
	}
	return work(l)
}

var hash = regexp.MustCompile("^[a-f0-9]{64}$")
var revision = regexp.MustCompile("^sha256:[a-f0-9]{64}$")
var ErrAdmission = errors.New("STORAGE_ADMISSION_RECHECK_FAILED")

// FenceInterrupted closes an exact interrupted claim without resetting its Hub
// job, advancing a draft or making the observation eligible again.
func FenceInterrupted(ctx context.Context, events *sql.DB, leader Fence, t Task, id, state string) error {
	if state != "claimed" && state != "bound" && state != "model_started" || id == "" || !hash.MatchString(t.Observation) || !revision.MatchString(t.Revision) {
		return Unknown
	}
	if e := leader.Check(ctx); e != nil {
		return e
	}
	tx, e := events.BeginTx(ctx, nil)
	if e != nil {
		return e
	}
	defer tx.Rollback()
	if e = CheckWritable(ctx, tx); e != nil {
		return e
	}
	var matched string
	e = tx.QueryRowContext(ctx, `UPDATE editorial_news.prepare_claims SET state='blocked_unknown',
 error_code='NEWS_PREPARE_INTERRUPTED_UNKNOWN',updated_at=now()
 WHERE instance_id=$1 AND observation_id=$2 AND claim_id=$3 AND profile_revision=$4 AND state=$5 RETURNING claim_id`,
		t.Instance, t.Observation, id, t.Revision, state).Scan(&matched)
	if e != nil || matched != id {
		return Unknown
	}
	payload, _ := json.Marshal(map[string]string{"from": state, "to": "blocked_unknown", "error_code": "NEWS_PREPARE_INTERRUPTED_UNKNOWN"})
	_, e = tx.ExecContext(ctx, `INSERT INTO editorial_news.prepare_claim_events(instance_id,observation_id,claim_id,event_type,payload)
 VALUES($1,$2,$3,'blocked_unknown',$4::jsonb)`, t.Instance, t.Observation, id, string(payload))
	if e != nil {
		return e
	}
	if e = leader.Check(ctx); e != nil {
		return e
	}
	if tx.Commit() != nil {
		return Unknown
	}
	return nil
}

type Gate func(context.Context, Task, func(json.RawMessage) error) error

// BeginClaim mirrors news_prepare_claims.begin_claim. Gate must hold the
// shared snapshot lock until this transaction commits. The callback receives
// the exact receipt produced by the trusted storage admission verifier.
func BeginClaim(ctx context.Context, events *sql.DB, leader Fence, gate Gate, t Task, evidence string) (string, error) {
	if gate == nil || t.Instance == "" || !hash.MatchString(t.Observation) || !hash.MatchString(evidence) || !revision.MatchString(t.Revision) || !hash.MatchString(t.Admission) {
		return "", ErrAdmission
	}
	var id string
	err := gate(ctx, t, func(receipt json.RawMessage) error {
		var r struct {
			Allowed            bool
			Operation, Profile string
			Instance           string `json:"instance_id"`
			Ready              string `json:"ready_sha256"`
			Policy             string `json:"policy_sha256"`
			Snapshot           string `json:"snapshot_sha256"`
		}
		if json.Unmarshal(receipt, &r) != nil || !r.Allowed || r.Operation != "new_preparation" || r.Profile != "news" || r.Instance != t.Instance || r.Ready != t.Admission || !hash.MatchString(r.Policy) || !hash.MatchString(r.Snapshot) {
			return ErrAdmission
		}
		tx, e := events.BeginTx(ctx, nil)
		if e != nil {
			return e
		}
		defer tx.Rollback()
		if e = CheckWritable(ctx, tx); e != nil {
			return e
		}
		e = tx.QueryRowContext(ctx, `INSERT INTO editorial_news.prepare_claims(instance_id,observation_id,claim_id,profile_revision,evidence_sha256,state)
 VALUES ($1,$2,gen_random_uuid(),$3,$4,'claimed') ON CONFLICT(instance_id,observation_id) DO NOTHING RETURNING claim_id`, t.Instance, t.Observation, t.Revision, evidence).Scan(&id)
		if e != nil {
			return e
		}
		payload, e := json.Marshal(map[string]any{"profile_revision": t.Revision, "evidence_sha256": evidence, "storage_admission": receipt})
		if e != nil {
			return e
		}
		if _, e = tx.ExecContext(ctx, `INSERT INTO editorial_news.prepare_claim_events(instance_id,observation_id,claim_id,event_type,payload)
 VALUES($1,$2,$3,'claimed',$4::jsonb)`, t.Instance, t.Observation, id, string(payload)); e != nil {
			return e
		}
		if e = leader.Check(ctx); e != nil {
			return e
		}
		if tx.Commit() != nil {
			return Unknown
		}
		return nil
	})
	if err != nil {
		return "", err
	}
	if id == "" {
		return "", ErrAdmission
	}
	return id, nil
}
