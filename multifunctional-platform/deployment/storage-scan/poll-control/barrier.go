package main

import (
	"context"
	"errors"
	"fmt"
	"time"
)

type registry interface {
	snapshot(context.Context) (activation, error)
	apply(context.Context, int64, string, string, []string) error
	fence(context.Context) (activation, func() error, error)
}
type channel interface {
	send(string) error
	receive() (string, error)
}

func transition(db registry, r int64, cmd, state string, ids []string) error {
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	return db.apply(ctx, r, cmd, state, ids)
}
func barrier(db registry, pipe channel, identity string, delay func()) (err error) {
	return barrierAt(db, pipe, identity, delay, 0)
}
func barrierAt(db registry, pipe channel, identity string, delay func(), expected int64) (err error) {
	ctx := context.Background()
	start, e := db.snapshot(ctx)
	if e != nil {
		return e
	}
	if !start.usable() || expected != 0 && start.Revision != expected {
		return conflict
	}
	pause := commandID(identity, start.Revision, "pause")
	resume := commandID(identity, start.Revision, "resume")
	// A disconnected transaction can have committed. Resolve it by reading
	// back the exact command, never by repeating an unknown mutation.
	_ = transition(db, start.Revision, pause, "paused", []string{})
	deadline := time.Now().Add(120 * time.Second)
	completed := false
	for {
		a, readErr := db.snapshot(ctx)
		if readErr != nil {
			// A fresh connection may recover a lost acknowledgement.
			a, readErr = db.snapshot(ctx)
		}
		if readErr != nil {
			return readErr
		}
		if a.paused(start, pause) {
			break
		}
		if !a.draining(start, pause) || time.Now().After(deadline) {
			return conflict
		}
		if a.Active == 0 {
			if completed {
				return errors.New("CONTROL_PAUSE_UNCONFIRMED")
			}
			completed = true
			_ = transition(db, start.Revision, pause, "paused", []string{})
			continue
		}
		delay()
	}
	// An owned pause is returned only if no intervening operator action occurred.
	safeToResume := true
	defer func() {
		if !safeToResume {
			err = errors.Join(err, errors.New("CONTROL_WRITERS_UNKNOWN"))
			return
		}
		a, x := db.snapshot(ctx)
		if x != nil || !a.paused(start, pause) {
			err = errors.Join(err, conflict)
			return
		}
		_ = transition(db, a.Revision, resume, "polling", start.IDs)
		after, x := db.snapshot(ctx)
		if x != nil || !after.resumed(start, resume) {
			err = errors.Join(err, errors.New("CONTROL_RESUME_UNKNOWN"))
			return
		}
		if err == nil {
			err = pipe.send(fmt.Sprintf("RESUMED %d %d", len(after.IDs), after.Revision))
		}
	}()
	current, release, e := db.fence(ctx)
	if e != nil {
		return e
	}
	defer func() {
		if release != nil {
			err = errors.Join(err, release())
		}
	}()
	if !current.paused(start, pause) {
		return conflict
	}
	safeToResume = false
	if e = pipe.send(fmt.Sprintf("PAUSED %d", current.Revision)); e != nil {
		return e
	}
	line, e := pipe.receive()
	if e != nil {
		return e
	}
	if line != "WRITERS_STOPPED" && line != "WRITERS_UNTOUCHED" && line != "WRITERS_RECOVERED" {
		return errors.New("CONTROL_PIPE_LOST")
	}
	e = release()
	release = nil
	if e != nil {
		return e
	}
	current, e = db.snapshot(ctx)
	if e != nil || !current.paused(start, pause) {
		return conflict
	}
	// The coordinator either never attempted a stop or verified compensation
	// for a partial stop before releasing the database fence.
	// Leave the actual resume and its second ownership check to the defer.
	if line == "WRITERS_UNTOUCHED" || line == "WRITERS_RECOVERED" {
		safeToResume = true
		return nil
	}
	if e = pipe.send("RELEASED"); e != nil {
		return e
	}
	line, e = pipe.receive()
	if e == nil && line != "WRITERS_RESTORED" {
		return errors.New("CONTROL_PIPE_LOST")
	}
	safeToResume = e == nil
	return e
}
