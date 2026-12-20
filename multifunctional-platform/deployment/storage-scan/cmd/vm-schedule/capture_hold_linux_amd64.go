package main

import (
	"encoding/json"
	"errors"
	"strconv"
)

// Static read-only queries from the pinned VM113 capture guest. Never take
// container names or query text from a job, a receipt or a model response.
const (
	captureHubSQL = `select json_build_object(
 'active_claims',(select count(*) from editorial_news.prepare_claims where state in ('claimed','bound','model_started')),
 'ready_candidates',(select count(*) from editorial_news.observations o left join editorial_news.prepare_claims c using(instance_id,observation_id)
   where o.instance_id='news-ru-production-vm113' and o.gate_accepted
    and o.decision='new_event' and o.gate_requested_use='summary'
    and o.published_at between extract(epoch from now())-7200 and extract(epoch from now())
    and (c.draft_id is not null or c.state not in ('blocked_unknown','review_required')) and not exists (
     select 1 from public.drafts d join public.jobs j on j.id=c.hub_job_id
     where d.id=c.draft_id and d.story_id=c.story_id and d.revision=c.draft_revision
       and d.state='review_pending' and d.scheduled_at is null
       and j.kind='edit' and j.state='succeeded' and j.owner is null and j.lease_until=0
       and ((c.state='completed' and c.result->>'state'='ready')
         or (c.state='review_required' and c.result->>'state'='review_required'))
       and c.result->>'draft_id'=c.draft_id::text and c.result->>'draft_sha256'=c.draft_sha256
       and c.result->>'draft_revision'=c.draft_revision::text
       and not exists (select 1 from public.hub_variants v where v.draft_id=d.id and v.state<>'review_pending')
    )),
 'open_dispatch',(select count(*) from public.hub_dispatches where state in ('planned','queued','pending','sending','unknown','blocked_unknown')),
 'mutation_leases',(select count(*) from public.hub_bridge_posts where coalesce(mutation_owner,'')<>'' or coalesce(mutation_until,0)<>0),
 'paused_targets',(select count(*) from public.hub_targets where paused))`
	captureControlSQL = `select json_build_object(
 'inflight_poll',(select count(*) from editorial_control.source_poll_leases where instance_id='news-ru-production-vm113' and state='active'),
 'polling_rev',(select activation_revision from editorial_control.profile_activation_state where instance_id='news-ru-production-vm113'),
 'polling_state',(select state from editorial_control.profile_activation_state where instance_id='news-ru-production-vm113'),
 'active_sources',(select jsonb_array_length(source_ids) from editorial_control.profile_activation_state where instance_id='news-ru-production-vm113'))`
	capturePauseSQL  = `select to_json(paused) from editorial_control where id='main'`
	captureControlDB = "news-ru-vm113-control-profile-control-postgres-1"
)

var errCaptureHold = errors.New("CAPTURE_LIVE_PAUSE_OR_WORK_GUARD_CHANGED")

// Preview only. The two samples are consecutive, not atomic. A changed
// lease prevents a parity claim without changing production scheduling.
func compareDryHold(run checkpointExec, dry []byte) error {
	var report struct {
		Hold json.RawMessage `json:"hold"`
	}
	if json.Unmarshal(dry, &report) != nil {
		return errCaptureHold
	}
	prior := switchObject(report.Hold)
	current, e := readCaptureHold(run, false)
	if e != nil {
		return e
	}
	if len(prior) != 9 || len(current) != 9 {
		return errCaptureHold
	}
	for _, k := range []string{"active_claims", "ready_candidates", "mutation_leases", "open_dispatch", "active_sources", "inflight_poll", "paused_targets", "polling_rev", "polling_state"} {
		v, ok := current[k]
		if !ok || v == nil || v != prior[k] {
			return errCaptureHold
		}
		if k == "polling_state" {
			if _, ok := v.(string); !ok {
				return errCaptureHold
			}
		} else {
			n, ok := v.(json.Number)
			if !ok {
				return errCaptureHold
			}
			if i, e := n.Int64(); e != nil || i < 0 {
				return errCaptureHold
			}
		}
	}
	return nil
}

func readCaptureHold(run checkpointExec, global bool) (map[string]json.Token, error) {
	raw, e := checkpointSQL(run, captureHubSQL)
	if e != nil {
		return nil, e
	}
	h := switchObject([]byte(raw))
	if len(h) != 5 {
		return nil, errCaptureHold
	}
	raw, e = run("/usr/bin/docker", "exec", captureControlDB, "sh", "-c", `exec psql -XAtq -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"`, "readback", "begin read only;"+captureControlSQL+";commit;")
	if e != nil {
		return nil, e
	}
	control := switchObject([]byte(raw))
	if len(control) != 4 {
		return nil, errCaptureHold
	}
	for _, k := range []string{"inflight_poll", "polling_rev", "polling_state", "active_sources"} {
		v, ok := control[k]
		if !ok {
			return nil, errCaptureHold
		}
		h[k] = v
	}
	if global {
		raw, e = checkpointSQL(run, capturePauseSQL)
		if e != nil {
			return nil, e
		}
		if raw != "true" && raw != "false" {
			return nil, errCaptureHold
		}
		h["global_paused"] = raw == "true"
	}
	return h, nil
}

// After the writer barrier the live pause belongs to the outer coordinator.
// Do not use the weaker post-barrier comparison before stopping the writers.
func pausedCaptureHold(run checkpointExec, revision int64, afterBarrier bool) (map[string]json.Token, error) {
	h, e := readCaptureHold(run, !afterBarrier)
	if e != nil {
		return nil, e
	}
	if revision <= 0 || h["polling_rev"] != json.Number(strconv.FormatInt(revision, 10)) || h["polling_state"] != "paused" || h["paused_targets"] != json.Number("2") || (!afterBarrier && h["global_paused"] != true) {
		return nil, errCaptureHold
	}
	for _, k := range []string{"active_claims", "ready_candidates", "mutation_leases", "open_dispatch", "active_sources", "inflight_poll"} {
		if h[k] != json.Number("0") {
			return nil, errCaptureHold
		}
	}
	return h, nil
}
