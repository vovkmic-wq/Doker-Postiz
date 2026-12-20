package renewal

import (
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"testing"
	"time"
)

func TestReadyForRestore(t *testing.T) {
	const pressure = "some avg10=29.99 avg60=31.00 avg300=0.1 total=45\nfull avg10=19.99 avg60=25.00\n"
	const memory = "MemFree: 1 kB\nMemAvailable:  2097153 kB\n"
	for _, tc := range []struct {
		name, io, mem string
		want          error
	}{
		{"ok", pressure, memory, nil},
		{"pressure some", "some avg10=30\nfull avg10=0", memory, ErrRestorePressure},
		{"pressure full", "some avg10=20\nfull avg10=20", memory, ErrRestorePressure},
		{"low memory", pressure, "MemAvailable: 2097152 kB", ErrRestorePressure},
		{"missing full", "some avg10=1", memory, ErrRestoreMetrics},
		{"missing available", pressure, "MemFree: 3000000 kB", ErrRestoreMetrics},
		{"NaN", "some avg10=NaN\nfull avg10=1", memory, ErrRestoreMetrics},
		{"wrong metric", "full avg10=1\nsome avg60=1", memory, ErrRestoreMetrics},
		{"duplicate", pressure + "some avg10=1", memory, ErrRestoreMetrics},
		{"duplicate memory", pressure, memory + memory, ErrRestoreMetrics},
		{"invalid units", pressure, "MemAvailable: 999999999 B", ErrRestoreMetrics},
	} {
		t.Run(tc.name, func(t *testing.T) {
			got := ReadyForRestore(context.Background(), func(path string) ([]byte, error) {
				switch path {
				case "/proc/pressure/io":
					return []byte(tc.io), nil
				case "/proc/meminfo":
					return []byte(tc.mem), nil
				default:
					return nil, os.ErrNotExist
				}
			})
			if got != tc.want {
				t.Fatal(got)
			}
		})
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	calls := 0
	err := ReadyForRestore(ctx, func(string) ([]byte, error) { calls++; cancel(); return []byte(pressure), nil })
	if calls != 1 || err != context.Canceled {
		t.Fatal(calls, err)
	}
	if err := ReadyForRestore(context.Background(), func(string) ([]byte, error) { return nil, os.ErrPermission }); err != os.ErrPermission {
		t.Fatal(err)
	}
}
func TestWaitForRestore(t *testing.T) {
	ctx := context.Background()
	calls := 0
	err := waitRestore(ctx, time.Second, time.Millisecond, func(probe context.Context) (bool, error) {
		calls++
		if _, ok := probe.Deadline(); !ok {
			t.Fatal("unbounded probe")
		}
		if calls == 1 {
			return false, fmt.Errorf("container: %w", &exec.ExitError{})
		}
		return calls == 3, nil
	})
	if err != nil || calls != 3 {
		t.Fatal(calls, err)
	}
	permanent := errors.New("bad config")
	if err := WaitForRestore(ctx, time.Minute, func(context.Context) (bool, error) { return false, permanent }); err != permanent {
		t.Fatal(err)
	}
	if err := WaitForRestore(ctx, 0, func(context.Context) (bool, error) { t.Fatal("probe past deadline"); return true, nil }); err != ErrRestoreNotReady {
		t.Fatal(err)
	}
	if err := WaitForRestore(ctx, 20*time.Millisecond, func(p context.Context) (bool, error) { <-p.Done(); return true, nil }); err != ErrRestoreNotReady {
		t.Fatal(err)
	}
	if err := WaitForRestore(ctx, 20*time.Millisecond, func(context.Context) (bool, error) { return false, nil }); err != ErrRestoreNotReady {
		t.Fatal(err)
	}
	parent, cancel := context.WithCancel(ctx)
	defer cancel()
	if err := WaitForRestore(parent, time.Minute, func(context.Context) (bool, error) { cancel(); return false, &exec.ExitError{} }); err != context.Canceled {
		t.Fatal(err)
	}
}
