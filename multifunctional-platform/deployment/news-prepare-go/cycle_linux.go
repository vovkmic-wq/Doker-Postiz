package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"path/filepath"
	"time"
)

// PreparationCycle owns no mutable journal or model session across iterations.
// Run supplies the current exclusive Hub leader, including after a reconnect.
type PreparationCycle struct {
	progress                                                  func(string) error
	Control, Events, Hub                                      *sql.DB
	Instance, Root, Runtime, Base, User, Password, Exclusions string
	Settings                                                  NativeSettings
	Authority                                                 Authority
	Selective, V3                                             bool
}

func (c PreparationCycle) Step(ctx context.Context, l *Leader) error {
	if c.Control == nil || c.Events == nil || c.Hub == nil || l == nil || c.Instance == "" || !filepath.IsAbs(c.Root) || filepath.Clean(c.Root) != c.Root {
		return ErrScope
	}
	if err := l.Check(ctx); err != nil {
		return err
	}
	client, err := NewOpenCode(c.Root, c.Runtime, c.Base, c.User, c.Password, l)
	if err != nil {
		return err
	}
	client.v3 = c.V3
	if c.V3 && (!c.Selective || !client.linked) {
		return ErrScope
	}
	check, cancel := context.WithTimeout(ctx, 10*time.Second)
	err = client.CheckVersion(check)
	cancel()
	if err != nil {
		return err
	}
	if c.progress != nil {
		client.fence = progressFence{l, c.progress}
	}
	j := &PGJournal{Events: c.Events, Root: filepath.Join(c.Root, "claims"), ActiveReady: c.Authority.ActiveReady, SelectiveReview: c.Selective, Store: RevisionStore{Control: c.Control, Hub: c.Hub, Leader: l, Now: time.Now, Gate: c.Authority.WithReceipt}}
	t, err := j.SelectNext(ctx, c.Instance, c.Settings, c.Exclusions, "")
	if err == sql.ErrNoRows {
		return nil
	}
	if err == Reconcile && j.Binding == (HubBinding{}) {
		return j.fenceAbandoned(ctx, c.Instance)
	}
	if err != nil {
		return err
	}
	return j.Execute(ctx, client, t)
}

// A previous leader may have lost its connection during inference. Never
// replay the model or continue to a second observation in this iteration.
func (j *PGJournal) fenceAbandoned(ctx context.Context, instance string) error {
	if err := j.Store.Leader.Check(ctx); err != nil {
		return err
	}
	rows, err := j.Events.QueryContext(ctx, `SELECT observation_id,profile_revision,claim_id::text,state FROM editorial_news.prepare_claims WHERE instance_id=$1 AND state IN ('claimed','bound','model_started') LIMIT 2`, instance)
	if err != nil {
		return err
	}
	defer rows.Close()
	t := Task{Instance: instance}
	var id, state string
	if !rows.Next() || rows.Scan(&t.Observation, &t.Revision, &id, &state) != nil || rows.Next() || rows.Err() != nil {
		return Reconcile
	}
	t.Admission, err = j.ActiveReady(ctx)
	if err != nil {
		return err
	}
	return j.Store.Gate(ctx, t, func(json.RawMessage) error { return FenceInterrupted(ctx, j.Events, j.Store.Leader, t, id, state) })
}
