package renewal

import (
	"context"
	"errors"
	"testing"
	"time"
)

func TestCapturePressureLockedReadOnce(t *testing.T) {
	const quiet = "some avg10=29.99\nfull avg10=19.99"
	failure := errors.New("PSI unreadable")
	for _, tc := range []struct {
		name, raw     string
		readErr, want error
	}{
		{"quiet", quiet, nil, nil},
		{"some", "some avg10=30\nfull avg10=0", nil, ErrCapturePressure},
		{"full", "some avg10=0\nfull avg10=20", nil, ErrCapturePressure},
		{"unknown", "some avg10=0", nil, ErrRestoreMetrics},
		{"failed", quiet, failure, failure},
		{"cancelled", quiet, nil, context.Canceled},
	} {
		t.Run(tc.name, func(t *testing.T) {
			ctx, cancel := context.WithCancel(t.Context())
			defer cancel()
			n := 0
			read := func(path string) ([]byte, error) {
				n++
				if path != "/proc/pressure/io" || n > 3 {
					t.Fatal(path, n)
				}
				if n < 3 {
					return []byte(quiet), nil
				}
				if tc.name == "cancelled" {
					cancel()
				}
				return []byte(tc.raw), tc.readErr
			}
			if err := waitCapturePressure(ctx, time.Second, time.Millisecond, read); err != nil || n != 2 {
				t.Fatal(n, err)
			}
			if err := capturePressureNow(ctx, read); !errors.Is(err, tc.want) || n != 3 {
				t.Fatal(n, err)
			}
			cancel()
			if err := capturePressureNow(ctx, read); err != context.Canceled || n != 3 {
				t.Fatal(n, err)
			}
		})
	}
}

func TestCaptureQuietSamples(t *testing.T) {
	const quiet = "some avg10=29.99\nfull avg10=19.99"
	samples := []string{quiet, "some avg10=30\nfull avg10=0", quiet, "some avg10=29\nfull avg10=20", quiet, quiet}
	n := 0
	err := waitCapturePressure(t.Context(), time.Second, time.Millisecond, func(path string) ([]byte, error) {
		if path != "/proc/pressure/io" || n >= len(samples) {
			t.Fatal(path, n)
		}
		n++
		return []byte(samples[n-1]), nil
	})
	if err != nil || n != 6 {
		t.Fatal(n, err)
	}
	for _, tc := range []struct {
		raw  string
		want error
	}{{"some avg10=NaN\nfull avg10=0", ErrRestoreMetrics}, {"some avg10=1", ErrRestoreMetrics}, {"some avg10=30\nfull avg10=2", ErrCapturePressure}} {
		err = waitCapturePressure(t.Context(), 50*time.Millisecond, time.Millisecond, func(string) ([]byte, error) { return []byte(tc.raw), nil })
		if !errors.Is(err, tc.want) {
			t.Fatal(err)
		}
	}
	ctx, cancel := context.WithCancel(t.Context())
	cancel()
	if err = waitCapturePressure(ctx, time.Second, time.Millisecond, nil); err != context.Canceled {
		t.Fatal(err)
	}
}
