package renewal

import (
	"testing"
	"time"
)

func TestRenewalWarnings(t *testing.T) {
	start := time.Date(2026, 12, 21, 1, 7, 24, 0, time.UTC)
	w := Window{Start: start, SwitchBy: start.Add(5423 * time.Second), Deadline: start.Add(9886 * time.Second), Retry: 4463, Budget: 9886, Projected: 356265630, Rate: 100000}
	partial := RenewalProgress{Verified: true, Total: 285012504, Received: 100000000}
	verified := RenewalProgress{Verified: true, Imported: true, Total: 285012504, Received: 285012504}
	for _, tc := range []struct {
		at          time.Time
		p           RenewalProgress
		code, stage string
		urgent      bool
	}{
		{start, RenewalProgress{}, "OK", "capture", false},
		{start.Add(20 * time.Minute), RenewalProgress{}, "CAPTURE_LATE", "capture", false},
		{start.Add(20 * time.Minute), partial, "OK", "transfer", false},
		{start.Add(55 * time.Minute), partial, "RETRY_RESERVE_AT_RISK", "transfer", false},
		{start.Add(55 * time.Minute), verified, "OK", "signer", false},
		{w.SwitchBy.Add(-15 * time.Minute), partial, "TRANSFER_LATE", "transfer", false},
		{w.SwitchBy.Add(-15 * time.Minute), verified, "SIGNER_LATE", "signer", false},
		{w.SwitchBy, verified, "RETRY_RESERVE_USED", "signer", true},
		{w.Deadline, verified, "EXPIRED", "signer", true},
	} {
		a := w.Warning(tc.at, tc.p)
		if a.Code != tc.code || a.Stage != tc.stage || a.Urgent != tc.urgent || (a.Action == "") != (a.Code == "OK") {
			t.Fatal(tc, a)
		}
	}
	if a := w.Warning(start, RenewalProgress{}); a.Forecast == nil || !a.Forecast.Equal(w.SwitchBy) {
		t.Fatal(a)
	}
	if a := w.Warning(start, partial); a.Forecast == nil || !a.Forecast.Equal(start.Add(2751*time.Second)) {
		t.Fatal(a)
	}
	for _, p := range []RenewalProgress{{Received: -1}, {Total: 1, Received: 1}, {Verified: true, Total: 1, Received: 2}, {Imported: true}, {Verified: true, Imported: true, Total: 1}, {Verified: true, Total: 1 << 62}} {
		if a := w.Warning(start, p); a.Code != "INVALID_PROGRESS" || a.Forecast != nil {
			t.Fatal(a)
		}
		if a := w.Warning(w.Deadline, p); a.Code != "EXPIRED" || !a.Urgent {
			t.Fatal(a)
		}
	}
	if a := (Window{}).Warning(start, partial); a.Code != "INVALID_WINDOW" || !a.Urgent {
		t.Fatal(a)
	}
}
