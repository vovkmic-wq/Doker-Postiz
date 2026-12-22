package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os/exec"
	"testing"
)

func TestSafeCaptureAbort(t *testing.T) {
	for _, mode := range []string{"before", "after", "mismatch", "unknown", "revision", "manual", "lost", "partial", "partial-lost", "partial-unknown"} {
		t.Run(mode, func(t *testing.T) {
			states := map[string]any{}
			for i := 1; i <= 7; i++ {
				states[fmt.Sprintf("%064x", i)] = map[string]any{"running": true, "status": "running", "started_at": "2026-12-01T10:00:00Z"}
			}
			initial, _ := json.Marshal(states)
			hold := map[string]any{"polling_rev": 23, "polling_state": "paused", "inflight_poll": 0, "active_sources": 0}
			proof := writerProof{}
			protocol := "WRITERS_UNTOUCHED"
			head := "echo PAUSED 23; "
			partial := mode == "partial" || mode == "partial-lost" || mode == "partial-unknown"
			if partial {
				proof.attempted = true
				protocol = "WRITERS_RECOVERED"
				states[fmt.Sprintf("%064x", 1)].(map[string]any)["started_at"] = "2026-12-01T10:01:00Z"
				if mode != "partial-unknown" {
					proof.recovered, _ = json.Marshal(states)
				}
			}
			if mode == "after" || mode == "unknown" {
				head += barrierRelease
				protocol = "WRITERS_RESTORED"
				proof.attempted = true
				if mode == "after" {
					proof.recovered = initial
				}
			}
			if mode == "manual" {
				hold["polling_state"] = "polling"
			}
			if mode == "revision" {
				hold["polling_rev"] = 24
			}
			if mode == "mismatch" {
				delete(states, fmt.Sprintf("%064x", 1))
			}
			preview, _ := json.Marshal(map[string]any{"writer_states": states, "hold": hold})
			failure := errors.New("capture refused")
			msg := proof.abort(failure, initial, preview, 23)
			_, safe := msg.(*safeCaptureAbort)
			if safe != (mode == "before" || mode == "after" || mode == "lost" || mode == "partial" || mode == "partial-lost") {
				t.Fatal(mode, safe)
			}
			if !safe {
				return
			}
			tail := "read -r m && [[ $m == " + protocol + " ]] || exit 5; echo RESUMED 66 24"
			lost := mode == "lost" || mode == "partial-lost"
			if lost {
				tail = "read -r m;exit 1"
			}
			e := withControlBarrier(exec.Command("/bin/bash", "-c", head+tail), 66, func(_ int64, _ func() bool, stop func() error) error {
				if proof.attempted && !partial {
					if err := stop(); err != nil {
						return err
					}
				}
				return msg
			})
			if !errors.Is(e, failure) || (e.Error() == failure.Error()) == lost || msg.(*safeCaptureAbort).partialResumed != (mode == "partial") {
				t.Fatal(e)
			}
		})
	}
}
