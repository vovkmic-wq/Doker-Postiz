package prepare

import (
	"context"
	"database/sql"
	"errors"
	"time"
)

type HubBinding struct{ Story, Material, Source, ExternalID, Config, Job string }

var Reconcile = errors.New("NEWS_PREPARE_MATERIAL_RECONCILE")

func CheckWritable(ctx context.Context, tx *sql.Tx) error {
	if _, e := tx.ExecContext(ctx, "SET LOCAL synchronous_commit=on"); e != nil {
		return e
	}
	var ok bool
	if e := tx.QueryRowContext(ctx, `SELECT NOT pg_is_in_recovery() AND current_setting('transaction_read_only')='off'
 AND current_setting('synchronous_commit')='on' AND current_setting('fsync')='on'`).Scan(&ok); e != nil || !ok {
		return ErrAdmission
	}
	return nil
}

// ClaimHub must run after the claim on the observation and before any model intent.
// Only exact, previously queued native edit jobs can cross the boundary.
func ClaimHub(ctx context.Context, db *sql.DB, leader Fence, b HubBinding, m Material) error {
	return claimHub(ctx, db, leader, b, m, nil)
}
func claimHub(ctx context.Context, db *sql.DB, leader Fence, b HubBinding, m Material, create func(context.Context, *sql.Tx) error) error {
	if b.Story == "" || b.Job == "" || b.Config == "" || b.Material == "" || b.Source == "" || b.ExternalID == "" || m.URL == "" || m.Text == "" || m.Title == "" {
		return Reconcile
	}
	tx, e := db.BeginTx(ctx, &sql.TxOptions{Isolation: sql.LevelSerializable})
	if e != nil {
		return e
	}
	defer tx.Rollback()
	if e = CheckWritable(ctx, tx); e != nil {
		return e
	}
	if create != nil {
		if err := create(ctx, tx); err != nil {
			return err
		}
	}
	var matched string
	e = tx.QueryRowContext(ctx, `SELECT id FROM public.materials m WHERE id=$1 AND story_id=$2 AND source_id=$3 AND external_id=$4 AND url=$5 AND title=$6 AND text=$7
 AND NOT EXISTS(SELECT FROM public.materials WHERE story_id=$2 AND id<>$1)
 AND NOT EXISTS(SELECT FROM public.drafts WHERE story_id=$2 AND channel_id='main')
 FOR UPDATE`, b.Material, b.Story, b.Source, b.ExternalID, m.URL, m.Title, m.Text).Scan(&matched)
	if e != nil {
		return Reconcile
	}
	key := "edit:main:" + b.Story + ":" + b.Config
	e = tx.QueryRowContext(ctx, `UPDATE public.jobs SET state='blocked_unknown',attempts=1
 WHERE key=$1 AND id=$2 AND subject_id=$3 AND config_id=$4 AND kind='edit'
 AND state='queued' AND attempts=0 AND owner IS NULL AND lease_until=0 AND error IS NULL RETURNING id`, key, b.Job, b.Story, b.Config).Scan(&matched)
	if e != nil {
		return Unknown
	}
	if e = leader.Check(ctx); e != nil {
		return e
	}
	if tx.Commit() != nil {
		return Unknown
	}
	return nil
}

// Run polls using a new single-session leader after a disconnect. The durable
// claim and hub state remain authoritative even when a session disappears.
type Cycle func(context.Context, *Leader) error

func Run(ctx context.Context, db *sql.DB, poll, timeout time.Duration, cycle Cycle, report func(error)) error {
	if db == nil || poll <= 0 || timeout <= 0 || cycle == nil || report == nil {
		return ErrAdmission
	}
	for ctx.Err() == nil {
		e := WithLeader(ctx, db, func(l *Leader) error {
			for ctx.Err() == nil {
				child, cancel := context.WithTimeout(ctx, timeout)
				e := l.Check(child)
				if e == nil {
					e = cycle(child, l)
				}
				if e == nil {
					e = child.Err()
				}
				cancel()
				if e != nil {
					return e
				}
				if !wait(ctx, poll) {
					return ctx.Err()
				}
			}
			return ctx.Err()
		})
		if ctx.Err() != nil {
			return ctx.Err()
		}
		report(e)
		if !wait(ctx, poll) {
			break
		}
	}
	return ctx.Err()
}
func wait(ctx context.Context, d time.Duration) bool {
	timer := time.NewTimer(d)
	defer timer.Stop()
	select {
	case <-ctx.Done():
		return false
	case <-timer.C:
		return true
	}
}
