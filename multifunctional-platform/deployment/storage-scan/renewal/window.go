// Package renewal computes the shared VM113 and OMV window. A schedule is
// never authority to sign, publish, or extend an existing generation.
package renewal

import (
	"errors"
	"time"
)

type Evidence struct {
	Backup, Restored, Issued, Expires     time.Time
	Size, Interval, BackupAge, RestoreAge int64
}

type Window struct {
	Deadline, Start, SwitchBy      time.Time
	Budget, Retry, Projected, Rate int64
}

func ceil(n, d int64) int64 { return n/d + min(1, n%d) }

func Plan(e Evidence, now time.Time) (Window, error) {
	if e.Backup.IsZero() || e.Restored.Before(e.Backup) || e.Issued.Before(e.Restored) ||
		!e.Expires.After(e.Issued) || now.Before(e.Restored) {
		return Window{}, errors.New("NEWS_BACKUP_CLOCK_INVALID")
	}
	for _, n := range []int64{e.Interval, e.BackupAge, e.RestoreAge} {
		if n <= 0 || n > int64((1<<63-1)/time.Second) {
			return Window{}, errors.New("NEWS_BACKUP_BUDGET_INVALID")
		}
	}
	if e.Size <= 0 || e.Size > 1<<60 {
		return Window{}, errors.New("NEWS_BACKUP_BUDGET_INVALID")
	}
	add := func(t time.Time, n int64) time.Time { return t.Add(time.Duration(n) * time.Second) }
	earlier := func(a, b time.Time) time.Time {
		if a.Before(b) {
			return a
		}
		return b
	}
	deadline := earlier(e.Expires, earlier(add(e.Backup, e.BackupAge), add(e.Restored, e.RestoreAge)))
	// Include the complete observed handoff through issuance, including waits.
	elapsed := int64(e.Issued.Sub(e.Restored)/time.Second) + 1
	rate := min(100000, max(1, e.Size/elapsed))
	projected := ceil(e.Size*5, 4)
	transfer := ceil(projected, rate)
	restore := max(480, int64(e.Restored.Sub(e.Backup)/time.Second)+1)
	const timer, capture, importer, verify, handoff = 300, 180, 300, 300, 300
	retry := timer + importer + transfer + verify
	budget := timer + capture + restore + importer + transfer + verify + handoff + retry
	if budget > int64((1<<63-1)/time.Second) {
		return Window{}, errors.New("NEWS_BACKUP_BUDGET_INVALID")
	}
	return Window{deadline, earlier(add(e.Backup, e.Interval), add(deadline, -budget)), add(deadline, -retry), budget, retry, projected, rate}, nil
}

func (w Window) Status(now time.Time, verified bool) string {
	switch {
	case !now.Before(w.Deadline):
		return "EXPIRED"
	case !now.Before(w.SwitchBy):
		return "RETRY_RESERVE_USED"
	case !now.Before(w.SwitchBy.Add(-15*time.Minute)) && verified:
		return "SIGNER_LATE"
	case !verified && (!now.Before(w.Start.Add(20*time.Minute)) || !now.Before(w.SwitchBy.Add(-15*time.Minute))):
		return "CAPTURE_LATE"
	default:
		return "OK"
	}
}
