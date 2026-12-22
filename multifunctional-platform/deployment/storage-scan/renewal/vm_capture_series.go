package renewal

import (
	"context"
	"encoding/json"
	"sort"
	"strings"
	"time"
)

// The supervisor must return the actual post-recovery readback. A failure at
// any point invalidates the batch, including loss of the acknowledgement.
type captureFence func(func(func() (string, error)) error) (document, error)
type captureStep func(context.Context) (document, error)

func captureSeries(ctx context.Context, cp, fence string, groups []any, steps map[string]captureStep, hold captureFence) ([]byte, error) {
	if !checkpointName.MatchString(cp) || !restoreFenceID.MatchString(fence) || len(steps) != len(restoreComponents) || hold == nil || len(groups) == 0 {
		return nil, badCapture
	}
	ids := append([]string(nil), restoreComponents[:]...)
	sort.Strings(ids)
	seen := map[string]bool{}
	for _, item := range groups {
		group := object(item)
		if name, _ := group["project"].(string); name == "" {
			return nil, badCapture
		}
		for _, row := range list(group["writers"]) {
			w := object(row)
			id, _ := w["container_id"].(string)
			service, _ := w["service"].(string)
			image, _ := w["image_id"].(string)
			network, _ := w["network_mode"].(string)
			if len(w) != 4 || !validPin.MatchString(id) || seen[id] || service == "" || network == "" || !engineImage.MatchString(image) {
				return nil, badCapture
			}
			seen[id] = true
		}
	}
	if len(seen) != 7 {
		return nil, badCapture
	}
	for _, id := range ids {
		if steps[id] == nil {
			return nil, badCapture
		}
	}
	var captures, checks []document
	var first, last string
	var previous time.Time
	started, complete, duplicate := false, false, false
	readback, e := hold(func(check func() (string, error)) error {
		if started || check == nil {
			duplicate = true
			return badCapture
		}
		started = true
		probe := func(id, phase string) (string, error) {
			if e := ctx.Err(); e != nil {
				return "", e
			}
			at, e := check()
			if e != nil {
				return "", e
			}
			ts := stamp(at)
			if !strings.HasSuffix(at, "Z") || ts.IsZero() || ts.Before(previous) {
				return "", badCapture
			}
			previous = ts
			checks = append(checks, document{"component_id": id, "phase": phase, "checked_at": at})
			return at, nil
		}
		for _, id := range ids {
			start, e := probe(id, "before")
			if e != nil {
				return e
			}
			if first == "" {
				first = start
			}
			facts, e := steps[id](ctx)
			if e != nil {
				return e
			}
			raw := canonical(facts)
			if facts["component_id"] != id || len(raw) == 0 || len(raw) > 1<<20 {
				return badCapture
			}
			end, e := probe(id, "after")
			if e != nil {
				return e
			}
			last = end
			captures = append(captures, document{"component_id": id, "started_at": start, "finished_at": end, "facts": document{"facts": json.RawMessage(raw), "facts_sha256": digest(raw)}})
		}
		complete = true
		return nil
	})
	if e != nil {
		return nil, e
	}
	if !complete || duplicate || ctx.Err() != nil {
		return nil, badCapture
	}
	roster, e := vmRoster(groups, readback)
	if e != nil {
		return nil, e
	}
	raw := canonical(document{
		"schema": "storage-checkpoint-capture-evidence-v2", "state": "captured_unsigned", "capture_authorization": "caller_supplied_unverified",
		"instance_id": instance, "profile": "news", "checkpoint_id": cp, "fence_id": fence, "approved_component_ids": ids, "approved_component_set_sha256": digest(canonical(ids)),
		"writer_roster": json.RawMessage(roster), "capture_interval": document{"opened_at": first, "closed_at": last}, "captures": captures, "quiescence_checks": checks, "boundary_signature": "absent", "owner_generation_evidence": "absent"})
	if len(raw) == 0 || len(raw) > 4<<20 {
		return nil, badCapture
	}
	return raw, nil
}
