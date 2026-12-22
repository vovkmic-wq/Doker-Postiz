package main

import (
	"bufio"
	"context"
	"errors"
	"slices"
	"strings"
	"testing"
)

type cancelChannel struct {
	simulatedPipe
	inputs []string
	drop   string
}

func (p *cancelChannel) receive() (string, error) {
	if len(p.inputs) == 0 {
		return "", errors.New("missing frame")
	}
	s := p.inputs[0]
	p.inputs = p.inputs[1:]
	return protocol{bufio.NewReaderSize(strings.NewReader(s), 64)}.receive()
}
func (p *cancelChannel) send(s string) error {
	if s == p.drop {
		return errors.New("lost acknowledgement")
	}
	return p.simulatedPipe.send(s)
}

type cancelRegistry struct {
	lostAck
	mode     string
	released int
}

func (db *cancelRegistry) fence(context.Context) (activation, func() error, error) {
	return db.a, func() error {
		db.released++
		switch db.mode {
		case "release_failed":
			return conflict
		case "manual":
			db.a.Actor = "operator"
		}
		return nil
	}, nil
}

func TestUntouched(t *testing.T) {
	const stop = "WRITERS_STOPPED\n"
	const cancel = "WRITERS_UNTOUCHED\n"
	const recovered = "WRITERS_RECOVERED\n"
	for _, tc := range []struct{ name, first, second, drop string }{
		{"recovered", recovered, "", ""}, {"late-recovery", stop, recovered, ""}, {"partial-recovery", "WRITERS_RECOVERED", "", ""},
		{"cancel", cancel, "", ""}, {"manual", cancel, "", ""}, {"release_failed", cancel, "", ""},
		{"late", stop, cancel, ""}, {"empty", "", "", ""}, {"partial", "WRITERS_UNTOUCHED", "", ""},
		{"early", cancel + stop, "", ""}, {"extra", cancel + "X", "", ""}, {"duplicate", cancel + cancel, "", ""},
		{"whitespace", " WRITERS_UNTOUCHED\n", "", ""}, {"long", strings.Repeat("X", 100) + "\n", "", ""},
		{"unexpected", "WRITERS_RESTORED\n", "", ""}, {"lost_pause", cancel, "", "PAUSED 4"},
		{"lost_resume", cancel, "", "RESUMED 1 5"}, {"lost_release", stop, cancel, "RELEASED"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			db := &cancelRegistry{mode: tc.name}
			db.a = activation{Profile: profile, Revision: 3, State: "polling", IDs: []string{"source"}}
			p := &cancelChannel{inputs: []string{tc.first, tc.second}, drop: tc.drop}
			e := barrierAt(db, p, strings.Repeat("a", 64), func() { t.Fatal("unexpected wait") }, 3)
			ok := tc.name == "cancel" || tc.name == "recovered"
			if (e == nil) != ok || db.released != 1 {
				t.Fatal(e, db.released)
			}
			if ok || tc.name == "lost_resume" {
				if db.calls != 2 || !db.a.usable() || db.a.Revision != 5 || len(p.inputs) != 1 {
					t.Fatal("resume was not unique")
				}
				if ok && !slices.Equal(p.lines, []string{"PAUSED 4", "RESUMED 1 5"}) {
					t.Fatal(p.lines)
				}
			} else if db.calls != 1 || db.a.State != "paused" || tc.name == "manual" && db.a.Actor != "operator" {
				t.Fatal("unsafe resume")
			}
		})
	}
}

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
