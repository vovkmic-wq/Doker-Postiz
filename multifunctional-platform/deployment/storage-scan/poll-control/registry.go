package main

import (
	"context"
	"crypto/sha1"
	"errors"
	"fmt"
	"github.com/jackc/pgx/v5"
	"slices"
	"time"
)

const instance = "news-ru-production-vm113"
const actor = "news-storage-maintenance"
const profile = "sha256:0aae13e3ab88d65efc650f825bef60e0908cad912e6ed695a680678bdc9be2d9"

var conflict = errors.New("CONTROL_STATE_CHANGED")

type activation struct {
	Profile                               string
	Revision                              int64
	State, Command, Actor                 string
	IDs                                   []string
	Active                                int
	Pending, PendingActor, PendingProfile string
	PendingRevision                       int64
}

func (a activation) usable() bool {
	return a.State == "polling" && a.Revision > 0 && len(a.IDs) > 0 && a.Pending == ""
}
func (a activation) paused(start activation, pause string) bool {
	return a.State == "paused" && a.Actor == actor && a.Command == pause && a.Pending == "" && len(a.IDs) == 0 && a.Revision == start.Revision+1 && a.Active == 0
}
func (a activation) resumed(start activation, resume string) bool {
	return a.usable() && a.Actor == actor && a.Command == resume && a.Revision == start.Revision+2 && slices.Equal(a.IDs, start.IDs)
}
func (a activation) draining(start activation, pause string) bool {
	return a.State == "polling" && a.Revision == start.Revision && a.Command == start.Command && a.Actor == start.Actor && slices.Equal(a.IDs, start.IDs) && a.Pending == pause && a.PendingActor == actor && a.PendingProfile == start.Profile && a.PendingRevision == start.Revision
}

// UUIDv5 URL namespace matches the maintenance commands recorded by registry.py.
func commandID(identity string, revision int64, action string) string {
	ns := []byte{0x6b, 0xa7, 0xb8, 0x11, 0x9d, 0xad, 0x11, 0xd1, 0x80, 0xb4, 0, 0xc0, 0x4f, 0xd4, 0x30, 0xc8}
	h := sha1.Sum(append(ns, fmt.Sprintf("%s:%s:%d:%s", instance, identity, revision, action)...))
	h[6] = (h[6] & 15) | 80
	h[8] = (h[8] & 63) | 128
	return fmt.Sprintf("%x-%x-%x-%x-%x", h[:4], h[4:6], h[6:8], h[8:10], h[10:16])
}

func read(ctx context.Context, c *pgx.Conn, profile string) (activation, error) {
	ctx, cancel := context.WithTimeout(ctx, 7*time.Second)
	defer cancel()
	a := activation{Profile: profile}
	var revision, pin string
	var config []byte
	err := c.QueryRow(ctx, `SELECT a.activation_revision,a.state,a.command_id::text,a.actor,a.source_ids,
 (SELECT count(*) FROM editorial_control.source_poll_leases l WHERE l.instance_id=a.instance_id AND l.state='active'),
 coalesce(p.command_id::text,''),coalesce(p.actor,''),coalesce(p.expected_profile_revision,''),coalesce(p.expected_activation_revision,0),
 a.profile_revision,a.plan_sha256,r.config
 FROM editorial_control.profile_activation_state a
 JOIN editorial_control.instances i ON i.instance_id=a.instance_id AND i.current_revision=a.profile_revision
 JOIN editorial_control.profile_revisions r ON r.instance_id=i.instance_id AND r.revision=i.current_revision
 LEFT JOIN editorial_control.source_poll_pause_requests p ON p.instance_id=i.instance_id AND p.state='pending'
 WHERE a.instance_id=$1 AND a.profile_revision=$2 AND
 (SELECT count(*) FROM editorial_control.source_poll_pause_requests q WHERE q.instance_id=a.instance_id AND q.state='pending')<=1`, instance, profile).Scan(&a.Revision, &a.State, &a.Command, &a.Actor, &a.IDs, &a.Active, &a.Pending, &a.PendingActor, &a.PendingProfile, &a.PendingRevision, &revision, &pin, &config)
	if err != nil {
		return activation{}, errors.New("CONTROL_READ_FAILED")
	}
	_, computed, e := compilePlan(config, revision, a.Command, a.Actor, a.State, a.IDs)
	if e != nil || computed != pin || !slices.IsSorted(a.IDs) || a.IDs == nil || a.Active < 0 {
		return activation{}, errors.New("CONTROL_PLAN_MISMATCH")
	}
	return a, nil
}
