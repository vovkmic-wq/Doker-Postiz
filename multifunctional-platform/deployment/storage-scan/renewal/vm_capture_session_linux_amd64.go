package renewal

import (
	"bytes"
	"context"
	"os"
	"sync/atomic"
	"time"
)

// PreparedCapture is single-use. The coordinator holds the observer lock,
// archive lock and control barrier until evidence is durable.
type PreparedCapture struct {
	recovered []byte

	c    nativeCapture
	dry  document
	used atomic.Bool
}

func (v VMInput) PrepareCapture(rev int64, policy string, host VMHost, uuid string) (*PreparedCapture, error) {
	if _, e := CaptureRequest(v.Pending, v.Package, rev, policy); e != nil {
		return nil, e
	}
	p := decode(v.Package)
	a, d := object(p["capture"]), object(p["dry"])
	c, e := nativePlan(a, []byte(dispatchText(p, "guest")))
	if e != nil {
		return nil, e
	}
	if uuid == "" || p["archive_uuid"] != uuid || d["archive_uuid"] != uuid || c.binding["boot_id"] != host.Boot || !bytes.Equal(canonical(c.binding["admission_directory_identity"]), canonical(host.Directory)) || !bytes.Equal(canonical(c.binding["observer_lock_identity"]), canonical(host.Lock)) {
		return nil, badBinding
	}
	return &PreparedCapture{c: c, dry: d}, nil
}

func (p *PreparedCapture) Run(ctx context.Context, check, stopped, after, arm func() error) ([]byte, []byte, error) {
	return p.runWith(ctx, check, stopped, after, arm, writerSupervisor{boot: dispatchText(p.c.binding, "boot_id"), run: localRestoreDocker, read: os.ReadFile})
}

func (p *PreparedCapture) runWith(ctx context.Context, check, stopped, after, arm func() error, s writerSupervisor) ([]byte, []byte, error) {
	if !p.used.CompareAndSwap(false, true) || check == nil || stopped == nil || after == nil || arm == nil || p.dry == nil {
		return nil, nil, badCapture
	}
	c := p.c
	if e := check(); e != nil {
		return nil, nil, e
	}
	if e := c.checkDB(ctx, s.run); e != nil {
		return nil, nil, e
	}
	states, e := c.states(ctx, s)
	if e != nil {
		return nil, nil, e
	}
	if !bytes.Equal(canonical(states), canonical(p.dry["writer_states"])) {
		return nil, nil, writerChanged
	}
	if e = check(); e != nil {
		return nil, nil, e
	}
	start := time.Now()
	var stops []document
	var readback document
	released := false
	release := func() error {
		if e := check(); e != nil {
			return e
		}
		if released {
			return badCapture
		}
		if e := stopped(); e != nil {
			return e
		}
		released = true
		return nil
	}
	probe := captureQuietChecks(ctx, check, func() error { return postgresQuiet(ctx, c.pins, s.run) }, after)
	fence := s.holdGuarded(ctx, c.groups, release, probe, &stops, states, check, arm, func(d document) { p.recovered = canonical(d) })
	raw, e := captureSeries(ctx, dispatchText(c.plan, "checkpoint_id"), dispatchText(c.plan, "fence_id"), c.groups, c.steps, func(body func(func() (string, error)) error) (document, error) {
		var err error
		readback, err = fence(body)
		return readback, err
	})
	if e != nil {
		return nil, nil, e
	}
	if !released || len(stops) != 7 || len(readback) != 7 {
		return nil, nil, badCapture
	}
	if e = check(); e != nil {
		return nil, nil, e
	}
	result, e := captureTerminal(raw, p.dry, readback, stops, time.Since(start))
	if e != nil {
		return nil, nil, e
	}
	return raw, result, nil
}

func captureQuietChecks(ctx context.Context, check, quiet, after func() error) func() error {
	first := true
	return func() error {
		if e := ctx.Err(); e != nil {
			return e
		}
		if e := check(); e != nil {
			return e
		}
		if e := quiet(); e != nil {
			return e
		}
		if first {
			if e := after(); e != nil {
				return e
			}
			first = false
		}
		return ctx.Err()
	}
}

func captureTerminal(raw []byte, dry, readback document, stops []document, elapsed time.Duration) ([]byte, error) {
	d := decode(raw)
	if d["state"] != "captured_unsigned" || len(list(d["captures"])) != 14 || len(list(d["quiescence_checks"])) != 28 || len(readback) != 7 || len(stops) != 7 || elapsed < 0 {
		return nil, badCapture
	}
	return CaptureResult(canonical(document{"diagnostic_schema": "capture-guest-terminal-v1", "outcome": "captured", "mode": "capture", "plan_sha": dry["plan_sha"], "capture_state": d["state"], "capture_sha256": digest(raw), "writers": len(readback), "components": 14, "quiescence_checks": 28, "writer_readback": readback, "capture_and_recovery_seconds": elapsed.Round(time.Millisecond).Seconds(), "pre_snapshot": dry["storage"], "pre_hold": dry["hold"], "writer_stops": stops}))
}

// VerifiedRecovery is set only by an exact generation readback of all seven writers.
func (p *PreparedCapture) VerifiedRecovery() []byte { return bytes.Clone(p.recovered) }
