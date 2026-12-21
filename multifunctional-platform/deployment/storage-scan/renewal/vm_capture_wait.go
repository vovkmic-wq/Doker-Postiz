package renewal

import (
	"context"
	"errors"
	"os"
	"time"
)

var ErrCapturePressure = errors.New("CAPTURE_IO_PRESSURE_HIGH")

// WaitCapturePressure must run before acquiring locks or pausing polling.
func WaitCapturePressure(ctx context.Context) error {
	return waitCapturePressure(ctx, 45*time.Second, time.Second, os.ReadFile)
}

// CheckCapturePressure takes a single fresh sample. Never sleep while fenced.
func CheckCapturePressure(ctx context.Context) error {
	return capturePressureNow(ctx, os.ReadFile)
}

func capturePressureNow(ctx context.Context, read func(string) ([]byte, error)) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	raw, err := read("/proc/pressure/io")
	if err != nil {
		return err
	}
	if err = ctx.Err(); err != nil {
		return err
	}
	if err = checkIOPressure(raw); err == ErrRestorePressure {
		return ErrCapturePressure
	}
	return err
}

func waitCapturePressure(ctx context.Context, timeout, interval time.Duration, read func(string) ([]byte, error)) error {
	quiet := 0
	err := waitRestore(ctx, timeout, interval, func(ctx context.Context) (bool, error) {
		switch e := capturePressureNow(ctx, read); e {
		case nil:
			quiet++
		case ErrCapturePressure:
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
