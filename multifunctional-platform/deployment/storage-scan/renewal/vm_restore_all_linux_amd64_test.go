package renewal

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"
)

// Replay only in a private copy. No handoff of the resulting bytes to an issuer.
func TestVMRestoreReplica(t *testing.T) {
	root := os.Getenv("NEWS_PRIVATE_RESTORE_REPLICA")
	if root == "" {
		t.Skip("requires private copy and independently pinned receipts")
	}
	pkg, e := os.ReadFile(filepath.Join(root, "package.json"))
	if e != nil || digest(pkg) != os.Getenv("NEWS_REPLICA_PACKAGE_SHA") {
		t.Fatal("package pin")
	}
	req := decode(pkg)
	cp, _ := req["checkpoint"].(string)
	if !checkpointName.MatchString(cp) || digest(canonical(document{"postgres": req["postgres"], "redis_image": req["redis_image"], "search_image": req["search_image"]})) != restoreProfile.engines {
		t.Fatal("image scope")
	}
	expected := os.Getenv("NEWS_REPLICA_CAPTURE_SHA")
	at := stamp(os.Getenv("NEWS_REPLICA_TIME"))
	if at.IsZero() {
		t.Fatal("receipt timestamp")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Minute)
	defer cancel()
	round := 0
	out, e := restoreAll(ctx, req, filepath.Join(root, cp), expected, root, func() error { round++; t.Log("checkpoint", round); return nil }, func() time.Time { return at })
	if e != nil {
		t.Fatalf("step %d: %v", round, e)
	}
	for _, key := range []string{"backup", "restore"} {
		b, _ := decode(out)[key].(string)
		env := map[string]string{"backup": "NEWS_REPLICA_BACKUP_SHA", "restore": "NEWS_REPLICA_RESTORE_SHA"}[key]
		if b == "" || digest([]byte(b)) != os.Getenv(env) {
			t.Fatal(key, "receipt differs")
		}
	}
}
func TestRestoreStageDeadlines(t *testing.T) {
	for _, delay := range []int{350, 240, 361} {
		ticks := 0
		e := awaitRestoreStage(func() error {
			if ticks < delay {
				return ErrRestorePressure
			}
			return nil
		}, func(d time.Duration) (time.Duration, error) { ticks++; return d, nil })
		if ticks != min(delay, 360) || (delay <= 360 && e != nil) || (delay > 360 && e != ErrRestorePressure) {
			t.Fatal(delay, ticks, e)
		}
	}
	if e := awaitRestoreStage(func() error { return ErrRestorePressure }, func(time.Duration) (time.Duration, error) { return 0, context.DeadlineExceeded }); e != context.DeadlineExceeded {
		t.Fatal(e)
	}
}
func TestSharedPressureAllowance(t *testing.T) {
	left := 2500 * time.Millisecond
	sleep := func(d time.Duration) (time.Duration, error) { return d, nil }
	n := 0
	if awaitRestoreCapacity(&left, func() error {
		n++
		if n == 1 {
			return ErrRestorePressure
		}
		return nil
	}, sleep) != nil || left != 1500*time.Millisecond {
		t.Fatal(left)
	}
	if awaitRestoreCapacity(&left, func() error { return ErrRestoreMetrics }, sleep) != ErrRestoreMetrics || left != 1500*time.Millisecond {
		t.Fatal("retried bad measurements")
	}
	if awaitRestoreCapacity(&left, func() error { return ErrRestorePressure }, sleep) != ErrRestorePressure || left != 0 {
		t.Fatal("budget renewed")
	}
	if awaitRestoreCapacity(&left, func() error { return nil }, sleep) != nil {
		t.Fatal("healthy sample refused")
	}
}
func TestRestoreEarlyRejection(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, e := restoreAll(ctx, nil, "", "", "", func() error { t.Fatal("unexpected access"); return nil }, time.Now); !errors.Is(e, context.Canceled) {
		t.Fatal(e)
	}
	if _, e := (VMInput{}).RestoreIsolated(context.Background(), "", "/var/tmp", nil); e == nil {
		t.Fatal("missing lock check")
	}
}
