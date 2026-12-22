package renewal

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"strings"
	"testing"
	"time"
)

func TestSeriesGuards(t *testing.T) {
	for _, mode := range []string{"ok", "lost", "clock", "duplicate", "missing", "resume", "wrong", "interrupted"} {
		t.Run(mode, func(t *testing.T) {
			var writers []any
			states := document{}
			for i := 0; i < 7; i++ {
				id := fmt.Sprintf("%064x", i+1)
				writers = append(writers, document{"container_id": id, "image_id": "sha256:" + id, "network_mode": "internal", "service": fmt.Sprint("s", i)})
				states[id] = document{"running": true}
			}
			steps := map[string]captureStep{}
			calls, checks := 0, 0
			for _, id := range restoreComponents {
				steps[id] = func(context.Context) (document, error) {
					calls++
					if mode == "interrupted" {
						return nil, errors.New("stop")
					}
					if mode == "wrong" {
						return document{"component_id": "bad"}, nil
					}
					return document{"component_id": id}, nil
				}
			}
			if mode == "missing" {
				delete(steps, "redis")
			}
			hold := func(fn func(func() (string, error)) error) (document, error) {
				check := func() (string, error) {
					checks++
					if checks == 2 && mode == "clock" {
						return "2026-01-01T00:00:00Z", nil
					}
					return "2026-02-01T00:00:00Z", nil
				}
				e := fn(check)
				if mode == "duplicate" {
					_ = fn(check)
				}
				if mode == "lost" {
					return nil, errors.New("unknown")
				}
				if mode == "resume" {
					delete(states, strings.Repeat("0", 63)+"1")
				}
				return states, e
			}
			raw, e := captureSeries(context.Background(), "news-vm113-123456abcdef", "fence", []any{document{"project": "test", "writers": writers}}, steps, hold)
			if mode == "ok" {
				if e != nil || calls != 14 || checks != 28 || len(list(decode(raw)["captures"])) != 14 {
					t.Fatal(e, calls, checks)
				}
			} else if e == nil || raw != nil || calls > 14 || mode == "missing" && calls != 0 {
				t.Fatal("invalid capture")
			}
		})
	}
}
func TestSeriesHistorical(t *testing.T) {
	dir := os.Getenv("NEWS_SERIES_TEST")
	if dir == "" {
		t.Skip("requires saved checkpoint")
	}
	load := func(name string) []byte {
		b, e := os.ReadFile(dir + "/" + name + ".json")
		if e != nil {
			t.Fatal(name)
		}
		return b
	}
	p := decode(load("package"))
	// Validate the real plan, but never execute any of its live drivers.
	drivers, err := captureSteps(object(object(p["capture"])["plan"]))
	if err != nil || len(drivers) != len(restoreComponents) {
		t.Fatal("historical driver plan", err)
	}
	r := decode(load("capture-result"))
	raw := load("capture")
	if digest(raw) != r["capture_sha256"] {
		t.Fatal("hash")
	}
	cap, e := captureDocument(raw)
	if e != nil {
		t.Fatal(e)
	}
	steps := map[string]captureStep{}
	for _, v := range list(cap["captures"]) {
		row := object(v)
		id := row["component_id"].(string)
		facts := object(object(row["facts"])["facts"])
		steps[id] = func(context.Context) (document, error) { return facts, nil }
	}
	i := 0
	checks := list(cap["quiescence_checks"])
	hold := func(fn func(func() (string, error)) error) (document, error) {
		e := fn(func() (string, error) { at := object(checks[i])["checked_at"].(string); i++; return at, nil })
		return object(r["writer_readback"]), e
	}
	got, e := captureSeries(context.Background(), cap["checkpoint_id"].(string), cap["fence_id"].(string), list(object(p["capture"])["independent_writer_roster"]), steps, hold)
	if e != nil || !bytes.Equal(got, canonical(cap)) {
		t.Fatal("capture mismatch", e)
	}
	var stops []document
	for _, v := range list(r["writer_stops"]) {
		stops = append(stops, object(v))
	}
	n, err := r["capture_and_recovery_seconds"].(json.Number).Float64()
	if err != nil {
		t.Fatal(err)
	}
	terminal, err := captureTerminal(raw, object(p["dry"]), object(r["writer_readback"]), stops, time.Duration(n*1e9))
	if err != nil || !bytes.Equal(terminal, canonical(r)) {
		t.Fatal("terminal mismatch", err)
	}
	a := object(p["capture"])
	var host VMHost
	b := object(a["binding"])
	host.Boot = dispatchText(b, "boot_id")
	if json.Unmarshal(canonical(b["admission_directory_identity"]), &host.Directory) != nil || json.Unmarshal(canonical(b["observer_lock_identity"]), &host.Lock) != nil {
		t.Fatal("host")
	}
	pkg := load("package")
	rev := number(a["paused_activation_revision"])
	pending := canonical(document{"checkpoint": p["checkpoint"], "package_sha256": digest(pkg), "plan_sha256": a["independent_plan_sha256"], "activation_revision": rev, "capture_performed": false})
	v := VMInput{Package: pkg, Pending: pending}
	if _, err = v.PrepareCapture(rev, dispatchText(a, "expected_live_policy_sha256"), host, dispatchText(p, "archive_uuid")); err != nil {
		t.Fatal(err)
	}
	host.Lock[1]++
	if _, err = v.PrepareCapture(rev, dispatchText(a, "expected_live_policy_sha256"), host, dispatchText(p, "archive_uuid")); err == nil {
		t.Fatal("lock changed")
	}
}
