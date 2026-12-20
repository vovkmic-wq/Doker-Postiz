package renewal

import (
	"context"
	"errors"
	"testing"
	"time"
)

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
