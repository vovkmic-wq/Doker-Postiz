package main

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"
)

func TestPausedCaptureHold(t *testing.T) {
	hub := map[string]any{"active_claims": 0, "ready_candidates": 0, "open_dispatch": 0, "mutation_leases": 0, "paused_targets": 2}
	control := map[string]any{"inflight_poll": 0, "polling_rev": 166, "polling_state": "paused", "active_sources": 0}
	pause := "true"
	calls := 0
	run := func(path string, args ...string) (string, error) {
		calls++
		q := args[len(args)-1]
		if path != "/usr/bin/docker" || !strings.HasPrefix(q, "begin read only;") || !strings.HasSuffix(q, ";commit;") {
			t.Fatal("not read only")
		}
		var row map[string]any
		switch q {
		case "begin read only;" + captureHubSQL + ";commit;":
			row = hub
		case "begin read only;" + captureControlSQL + ";commit;":
			row = control
			if args[1] != captureControlDB {
				t.Fatal("control")
			}
		case "begin read only;" + capturePauseSQL + ";commit;":
			return pause, nil
		default:
			t.Fatal("unknown SQL")
		}
		raw, _ := json.Marshal(row)
		return string(raw), nil
	}
	sample, e := readCaptureHold(run, false)
	if e != nil {
		t.Fatal(e)
	}
	dry, _ := json.Marshal(map[string]any{"hold": sample})
	if e = compareDryHold(run, dry); e != nil {
		t.Fatal(e)
	}
	control["inflight_poll"] = 1
	if compareDryHold(run, dry) != errCaptureHold {
		t.Fatal("missed lease")
	}
	control["inflight_poll"] = 0
	for _, after := range []bool{false, true} {
		calls = 0
		h, e := pausedCaptureHold(run, 166, after)
		if e != nil || len(h) != 7+calls || after != (calls == 2) {
			t.Fatal(e, calls, h)
		}
		for _, row := range []map[string]any{hub, control} {
			for k, old := range row {
				for _, invalid := range []any{nil, 1, "0", false, 0.5} {
					row[k] = invalid
					if _, e = pausedCaptureHold(run, 166, after); e != errCaptureHold {
						t.Fatal(k, invalid, e)
					}
				}
				row[k] = old
			}
		}
	}
	for _, pause = range []string{"false", "true\ntrue", "1", ""} {
		if _, e := pausedCaptureHold(run, 166, false); e != errCaptureHold {
			t.Fatal(pause, e)
		}
	}
	lost := errors.New("connection lost")
	if _, e := pausedCaptureHold(func(string, ...string) (string, error) { return "", lost }, 166, false); e != lost {
		t.Fatal(e)
	}
}

func TestDryMismatchFields(t *testing.T) {
	a := []byte(`{"hold":{"inflight_poll":1},"writer_states":{"private":"x"}}`)
	if dryMismatch(a, a) != nil {
		t.Fatal("same")
	}
	for raw, key := range map[string]string{
		`{"hold":{"inflight_poll":0},"writer_states":{"private":"x"}}`: "hold.inflight_poll",
		`{"hold":{"inflight_poll":1},"writer_states":{"private":"y"}}`: "writer_states",
	} {
		if e := dryMismatch(a, []byte(raw)); e == nil || e.Error() != "NATIVE_DRY_MISMATCH "+key {
			t.Fatal(e)
		}
	}
}
