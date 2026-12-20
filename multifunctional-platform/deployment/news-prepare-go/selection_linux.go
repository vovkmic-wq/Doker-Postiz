package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"reflect"
)

// SelectNext binds one observation on a fresh journal. It never writes a claim.
// Execute revalidates the binding under the leader before any model request.
func (j *PGJournal) SelectNext(ctx context.Context, instance string, settings NativeSettings, exclusions, pin string) (Task, error) {
	var zero Task
	if instance == "" || j.Store.Leader == nil || j.Events == nil || j.Store.Control == nil || j.ActiveReady == nil || j.Store.Now == nil || j.Binding != (HubBinding{}) || settings.Channel["enabled"] != true {
		return zero, ErrScope
	}
	if e := j.Store.Leader.Check(ctx); e != nil {
		return zero, e
	}
	t := Task{Instance: instance, Channel: settings.Channel}
	var raw []byte
	var activation int64
	var plan string
	e := j.Store.Control.QueryRowContext(ctx, `SELECT i.current_revision,r.config,a.activation_revision,a.plan_sha256
FROM editorial_control.instances i JOIN editorial_control.profile_revisions r ON r.instance_id=i.instance_id AND r.revision=i.current_revision
JOIN editorial_control.profile_activation_state a ON a.instance_id=i.instance_id AND a.profile_revision=i.current_revision
WHERE i.instance_id=$1 AND a.state='polling' AND NOT EXISTS(SELECT FROM editorial_control.source_poll_pause_requests WHERE instance_id=$1 AND state='pending')`, instance).Scan(&t.Revision, &raw, &activation, &plan)
	if e != nil {
		return zero, e
	}
	var cfg obj
	if json.Unmarshal(raw, &cfg) != nil || cfg["instance_id"] != instance || !revision.MatchString(t.Revision) || activation < 1 || !hash.MatchString(plan) {
		return zero, ErrScope
	}
	var active bool
	if e = j.Events.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM editorial_news.prepare_claims WHERE instance_id=$1 AND state IN ('claimed','bound','model_started'))`, instance).Scan(&active); e != nil {
		return zero, e
	}
	if active {
		return zero, Reconcile
	}
	entries, e := ReadDiagnosticDigest(ctx, j.Events, cfg, exclusions, pin)
	if e != nil {
		return zero, e
	}
	for _, d := range entries {
		if d.Decision != "new_event" {
			continue
		}
		n := settings.Sources[d.Source]
		if n == nil || n["id"] != d.Source || n["enabled"] != true {
			return zero, ErrScope
		}
		b, e := ReadRegistry(ctx, j.Store.Control, t, d.Source, n)
		if e == sql.ErrNoRows {
			return zero, ErrScope
		}
		if e != nil {
			return zero, e
		}
		if b.Activation != activation || b.Plan != plan || !reflect.DeepEqual(b.Config, cfg) {
			return zero, ErrScope
		}
		if requiresFacts(n) && !factPermission(b, n) {
			continue
		}
		v, e := ReadSourceInput(ctx, j.Events, b, d, exclusions)
		if e == sql.ErrNoRows {
			return zero, ErrScope
		}
		if e != nil {
			return zero, e
		}
		if !b.InScope(v.Item, j.Store.Now()) {
			continue
		}
		if t.Admission, e = j.ActiveReady(ctx); e != nil {
			return zero, e
		}
		if e = j.Store.Leader.Check(ctx); e != nil {
			return zero, e
		}
		j.Store.Binding = b
		j.Store.Native = n
		j.sourcePolicies = settings.Sources
		if e = j.PlanIngest(ctx, settings.ConfigID, d.Source, v.Item.ID, settings.WindowDays); e != nil {
			return zero, e
		}
		bound, err := j.BindCandidate(ctx, t, d, exclusions)
		if err == sql.ErrNoRows {
			return zero, ErrScope
		}
		return bound, err
	}
	return zero, sql.ErrNoRows
}
