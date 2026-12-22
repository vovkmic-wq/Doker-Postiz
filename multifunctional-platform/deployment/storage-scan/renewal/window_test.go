package renewal

import (
	"testing"
	"time"
)

func TestGeneration20(t *testing.T) {
	issued, err := time.Parse(time.RFC3339Nano, "2026-12-20T16:52:10.908931Z")
	if err != nil {
		t.Fatal(err)
	}
	backup, err := time.Parse(time.RFC3339Nano, "2026-12-20T16:09:04.428379Z")
	if err != nil {
		t.Fatal(err)
	}
	restored, err := time.Parse(time.RFC3339Nano, "2026-12-20T16:12:42.159146Z")
	if err != nil {
		t.Fatal(err)
	}
	e := Evidence{backup, restored, issued, issued.Add(11 * time.Hour), 285012504, 39600, 86400, 604800}
	w, err := Plan(e, issued)
	if err != nil || w.Budget != 9886 || w.Retry != 4463 || w.Projected != 356265630 || w.Start.Format(time.RFC3339Nano) != "2026-12-21T01:07:24.908931Z" {
		t.Fatal(w, err)
	}
	for _, tc := range []struct {
		at       time.Time
		verified bool
		want     string
	}{
		{w.Start, false, "OK"}, {w.Start.Add(20 * time.Minute), false, "CAPTURE_LATE"},
		{w.SwitchBy.Add(-15 * time.Minute), true, "SIGNER_LATE"}, {w.SwitchBy, true, "RETRY_RESERVE_USED"}, {w.Deadline, true, "EXPIRED"},
	} {
		if w.Status(tc.at, tc.verified) != tc.want {
			t.Fatal(tc)
		}
	}
	e.BackupAge = 7200
	w, err = Plan(e, issued)
	if err != nil || !w.Deadline.Equal(e.Backup.Add(2*time.Hour)) {
		t.Fatal(w, err)
	}
	e.Size = 1 << 60
	if _, err = Plan(e, issued); err == nil {
		t.Fatal("overflow accepted")
	}
}
