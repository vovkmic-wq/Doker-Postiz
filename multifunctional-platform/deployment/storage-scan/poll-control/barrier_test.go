package main

import (
	"context"
	"errors"
	"strings"
	"testing"
)

type lostAck struct {
	a     activation
	calls int
}

func (l *lostAck) snapshot(context.Context) (activation, error) { return l.a, nil }
func (l *lostAck) apply(_ context.Context, r int64, id, state string, ids []string) error {
	l.calls++
	l.a = activation{Profile: profile, Revision: r + 1, Actor: actor, State: state, Command: id, IDs: ids}
	return errors.New("lost acknowledgement")
}
func (l *lostAck) fence(context.Context) (activation, func() error, error) {
	return l.a, func() error { return nil }, nil
}
func TestCommittedWithoutAcknowledgement(t *testing.T) {
	id := strings.Repeat("a", 64)
	if commandID(id, 165, "pause") != "9cb7e565-4554-5a1d-a17e-3fe260aab97e" {
		t.Fatal("command identity")
	}
	for _, manual := range []bool{false, true} {
		db := &lostAck{a: activation{Revision: 165, Profile: profile, State: "polling", IDs: []string{"source"}}}
		pipe := &simulatedPipe{hook: func(line string) {
			if manual && line == "RELEASED" {
				db.a.Actor = "operator"
			}
		}}
		if barrierAt(db, pipe, id, func() { t.Fatal("unexpected wait") }, 164) == nil || db.calls != 0 {
			t.Fatal("stale revision paused")
		}
		err := barrierAt(db, pipe, id, func() { t.Fatal("unexpected wait") }, 165)
		if manual {
			if err == nil || db.calls != 1 || db.a.Actor != "operator" {
				t.Fatal("manual pause changed")
			}
		} else if err != nil || db.calls != 2 || db.a.Revision != 167 || !db.a.usable() {
			t.Fatal("unexpected replay", err)
		}
	}
}
