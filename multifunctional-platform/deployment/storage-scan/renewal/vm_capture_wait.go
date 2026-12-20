package renewal

import (
	"context"
	"errors"
	"os"
	"time"
)

var ErrCapturePressure = errors.New("CAPTURE_IO_PRESSURE_HIGH")

// WaitCapturePressure requires two consecutive quiet samples before stopping writers.
func WaitCapturePressure(ctx context.Context) error {
	return waitCapturePressure(ctx, 45*time.Second, time.Second, os.ReadFile)
}
func waitCapturePressure(ctx context.Context, timeout, interval time.Duration, read func(string) ([]byte, error)) error {
	quiet := 0
	err := waitRestore(ctx, timeout, interval, func(ctx context.Context) (bool, error) {
		raw, err := read("/proc/pressure/io")
		if err != nil {
			return false, err
		}
		switch e := checkIOPressure(raw); e {
		case nil:
			quiet++
		case ErrRestorePressure:
			quiet = 0
		default:
			return false, e
		}
		return quiet == 2, nil
	})
	if err == ErrRestoreNotReady {
		return ErrCapturePressure
	}
	return err
}
