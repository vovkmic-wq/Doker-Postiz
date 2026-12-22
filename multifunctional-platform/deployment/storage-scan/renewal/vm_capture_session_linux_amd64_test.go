package renewal

import (
	"context"
	"errors"
	"testing"
)

func TestCaptureQuietSequence(t *testing.T) {
	for _, stage := range []string{"ok", "cancel", "lock", "clients", "hold"} {
		t.Run(stage, func(t *testing.T) {
			ctx, cancel := context.WithCancel(t.Context())
			defer cancel()
			var got string
			fail := errors.New("stop")
			step := func(name, letter string) func() error {
				return func() error {
					got += letter
					if stage == name {
						return fail
					}
					return nil
				}
			}
			probe := captureQuietChecks(ctx, step("lock", "L"), step("clients", "Q"), step("hold", "H"))
			if stage == "cancel" {
				cancel()
			}
			e := probe()
			if stage == "ok" {
				if e != nil {
					t.Fatal(e)
				}
				for i := 1; i < 28; i++ {
					if e = probe(); e != nil {
						t.Fatal(e)
					}
				}
				if len(got) != 57 || got[:5] != "LQHLQ" {
					t.Fatal(got)
				}
			} else if e == nil || got != map[string]string{"cancel": "", "lock": "L", "clients": "LQ", "hold": "LQH"}[stage] {
				t.Fatal(e, got)
			}
		})
	}
}
func TestCaptureSessionOnce(t *testing.T) {
	p := PreparedCapture{dry: document{}}
	n := 0
	check := func() error { n++; return badBinding }
	for i := 0; i < 2; i++ {
		if raw, out, e := p.Run(t.Context(), check, check, check, check); e == nil || raw != nil || out != nil {
			t.Fatal("unconfirmed result")
		}
	}
	if n != 1 {
		t.Fatal("repeated attempt")
	}
}
