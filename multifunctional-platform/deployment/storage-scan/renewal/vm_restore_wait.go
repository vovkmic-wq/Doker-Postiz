package renewal

import (
	"context"
	"errors"
	"math"
	"os/exec"
	"strconv"
	"strings"
	"time"
)

var (
	ErrRestorePressure = errors.New("STORAGE_RESTORE_RESOURCE_PRESSURE")
	ErrRestoreMetrics  = errors.New("STORAGE_RESTORE_METRICS_INVALID")
	ErrRestoreNotReady = errors.New("STORAGE_RESTORE_TARGET_NOT_READY")
)

// ReadyForRestore samples the host afresh before each isolated restore.
// A missing or malformed measurement never counts as available capacity.
func ReadyForRestore(ctx context.Context, readFile func(string) ([]byte, error)) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	pressure, err := readFile("/proc/pressure/io")
	if err != nil {
		return err
	}
	if err = ctx.Err(); err != nil {
		return err
	}
	memory, err := readFile("/proc/meminfo")
	if err != nil {
		return err
	}
	if err = ctx.Err(); err != nil {
		return err
	}
	ioErr := checkIOPressure(pressure)
	if ioErr != nil && ioErr != ErrRestorePressure {
		return ioErr
	}
	var available uint64
	found := false
	for _, line := range strings.Split(string(memory), "\n") {
		if !strings.HasPrefix(line, "MemAvailable:") {
			continue
		}
		f := strings.Fields(line)
		if found || len(f) != 3 || f[0] != "MemAvailable:" || f[2] != "kB" {
			return ErrRestoreMetrics
		}
		available, err = strconv.ParseUint(f[1], 10, 64)
		if err != nil {
			return ErrRestoreMetrics
		}
		found = true
	}
	if !found {
		return ErrRestoreMetrics
	}
	if ioErr != nil || available <= 2*1024*1024 {
		return ErrRestorePressure
	}
	return nil
}

func checkIOPressure(pressure []byte) error {
	values := map[string]float64{}
	for _, line := range strings.Split(string(pressure), "\n") {
		f := strings.Fields(line)
		if len(f) == 0 || (f[0] != "some" && f[0] != "full") {
			continue
		}
		if _, exists := values[f[0]]; exists || len(f) < 2 {
			return ErrRestoreMetrics
		}
		raw, ok := strings.CutPrefix(f[1], "avg10=")
		v, e := strconv.ParseFloat(raw, 64)
		if !ok || e != nil || math.IsNaN(v) || math.IsInf(v, 0) || v < 0 || v > 100 {
			return ErrRestoreMetrics
		}
		values[f[0]] = v
	}
	if len(values) != 2 {
		return ErrRestoreMetrics
	}
	// "some" includes partial stalls from a single background reader. Keep it
	// as a coarse safety bound; "full" is the hard all-tasks-stalled signal.
	if values["some"] >= 60 || values["full"] >= 20 {
		return ErrRestorePressure
	}
	return nil
}

// WaitForRestore checks immediately and then one second after each unsuccessful
// probe. Callers must pass the supplied context to the subprocess.
func WaitForRestore(ctx context.Context, timeout time.Duration, check func(context.Context) (bool, error)) error {
	return waitRestore(ctx, timeout, time.Second, check)
}

func waitRestore(ctx context.Context, timeout, interval time.Duration, check func(context.Context) (bool, error)) error {
	probe, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	expired := func() error {
		if err := ctx.Err(); err != nil {
			return err
		}
		if probe.Err() != nil {
			return ErrRestoreNotReady
		}
		if deadline, _ := probe.Deadline(); !time.Now().Before(deadline) {
			return ErrRestoreNotReady
		}
		return nil
	}
	for {
		if err := expired(); err != nil {
			return err
		}
		ready, err := check(probe)
		if e := expired(); e != nil {
			return e
		}
		var exit *exec.ExitError
		if err != nil && !errors.As(err, &exit) {
			return err
		}
		if err == nil && ready {
			return nil
		}
		timer := time.NewTimer(interval)
		select {
		case <-probe.Done():
			timer.Stop()
		case <-timer.C:
		}
	}
}
