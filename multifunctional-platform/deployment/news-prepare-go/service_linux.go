package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strconv"
	"syscall"
	"time"
)

const statusPath = "/tmp/news-prepare-status.json"

type progress struct {
	Version string `json:"version"`
	PID     int    `json:"backend_pid"`
	Phase   string `json:"phase"`
	At      int64  `json:"timestamp"`
	Errors  int    `json:"consecutive_errors"`
}

func saveProgress(path string, p progress) error {
	f, e := os.CreateTemp(filepath.Dir(path), ".news-status-*")
	if e != nil {
		return e
	}
	defer os.Remove(f.Name())
	e = json.NewEncoder(f).Encode(p)
	if e == nil {
		e = f.Sync()
	}
	if closeErr := f.Close(); e != nil || closeErr != nil {
		return ErrScope
	}
	return os.Rename(f.Name(), path)
}
func healthy(ctx context.Context, db *sql.DB, p progress, now time.Time, age, limit int) bool {
	if age < 120 || age > 3600 || limit < 1 || limit > 10 || p.Version != "0.15.28" || p.PID < 1 || p.Errors < 0 || p.Errors >= limit || p.At > now.Unix() || p.At < now.Unix()-int64(age) {
		return false
	}
	switch p.Phase {
	case "leader_acquired", "cycle_complete", "model_call_started", "cycle_error":
	default:
		return false
	}
	var held bool
	return db.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM pg_locks WHERE locktype='advisory' AND mode='ExclusiveLock' AND granted AND pid=$2 AND database=(SELECT oid FROM pg_database WHERE datname=current_database()) AND classid=((hashtextextended($1,0)>>32)&4294967295)::oid AND objid=(hashtextextended($1,0)&4294967295)::oid AND objsubid=1)`, lockName, p.PID).Scan(&held) == nil && held
}
func number(key string, fallback int) int {
	v, ok := os.LookupEnv(key)
	if !ok {
		return fallback
	}
	n, e := strconv.Atoi(v)
	if e != nil {
		return -1
	}
	return n
}
func (c PreparationCycle) Health(ctx context.Context) bool {
	var p progress
	f, e := os.Lstat(statusPath)
	if e != nil || !f.Mode().IsRegular() || f.Size() > 2048 || f.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) {
		return false
	}
	b, e := os.ReadFile(statusPath)
	return e == nil && uniqueJSON(b) && json.Unmarshal(b, &p) == nil && healthy(ctx, c.Hub, p, time.Now(), number("EDITORIAL_PREPARE_PROGRESS_MAX_AGE_SECONDS", 1200), number("EDITORIAL_PREPARE_MAX_CONSECUTIVE_ERRORS", 3))
}

type progressFence struct {
	*Leader
	report func(string) error
}

func (f progressFence) Check(ctx context.Context) error {
	if e := f.Leader.Check(ctx); e != nil {
		return e
	}
	return f.report("model_call_started")
}

// Never print wrapped errors: drivers may include source text or credentials.
func cycleFailure(err error) string {
	for _, known := range []error{ErrAdmission, ErrScope, Lost, Reconcile, Unknown} {
		if errors.Is(err, known) {
			return known.Error()
		}
	}
	if errors.Is(err, context.DeadlineExceeded) {
		return "NEWS_PREPARE_TIMEOUT"
	}
	return "NEWS_PREPARE_UNCLASSIFIED"
}

func (c PreparationCycle) Serve(ctx context.Context) error {
	tick := number("EDITORIAL_PREPARE_TICK_SECONDS", 15)
	if tick < 5 || tick > 300 {
		return ErrScope
	}
	p := progress{Version: "0.15.28"}
	report := func(phase string) error {
		p.Phase = phase
		p.At = time.Now().Unix()
		return saveProgress(statusPath, p)
	}
	return Run(ctx, c.Hub, time.Duration(tick)*time.Second, 45*time.Minute, func(ctx context.Context, l *Leader) error {
		p.PID = l.pid
		if e := report("leader_acquired"); e != nil {
			return e
		}
		c.progress = report
		if e := c.Step(ctx, l); e != nil {
			return e
		}
		p.Errors = 0
		return report("cycle_complete")
	}, func(err error) {
		p.Errors++
		_ = report("cycle_error")
		println("NEWS_PREPARE_CYCLE_FAILED", cycleFailure(err))
	})
}
