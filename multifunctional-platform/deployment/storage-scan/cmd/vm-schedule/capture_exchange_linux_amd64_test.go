package main

import (
	"context"
	"os/exec"
	"testing"
	"time"
)

func TestCaptureExchange(t *testing.T) {
	for _, tc := range []struct {
		name, reply, result string
		ok                  bool
	}{
		{"both", "RELEASED", "RESUMED 66 165", true},
		{"no_release", "ERROR", "RESUMED 66 165", false},
		{"wrong_sources", "RELEASED", "RESUMED 65 165", false},
		{"old_revision", "RELEASED", "RESUMED 66 164", false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
			defer cancel()
			control := exec.CommandContext(ctx, "/bin/bash", "-ec", `
 echo PAUSED 164
 read -r line; test "$line" = WRITERS_STOPPED
 echo "$1"
 read -r line; test "$line" = WRITERS_RESTORED
 echo "$2"
 `, "control", tc.reply, tc.result)
			e := withControlBarrier(control, 66, func(rev int64, alive func() bool, stopped func() error) error {
				if rev != 164 || !alive() {
					return badRead
				}
				capture := exec.CommandContext(ctx, "/bin/bash", "-ec", `
 echo WRITERS_STOPPED >&3
 read -r ack <&4; test "$ack" = RELEASED
 `)
				return runFencedCapture(capture, stopped)
			})
			if ctx.Err() != nil || (e == nil) != tc.ok {
				t.Fatal(e, ctx.Err())
			}
		})
	}
}
