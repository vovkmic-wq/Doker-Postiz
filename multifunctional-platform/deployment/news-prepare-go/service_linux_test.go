package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func checkProgress(t *testing.T, ctx context.Context, db *sql.DB, l *Leader) {
	now := time.Now()
	p := progress{"0.15.28", l.pid, "cycle_complete", now.Unix(), 0}
	path := filepath.Join(t.TempDir(), "status")
	if saveProgress(path, p) != nil {
		t.Fatal("write")
	}
	var got progress
	data, e := os.ReadFile(path)
	if e != nil || json.Unmarshal(data, &got) != nil || got != p || !healthy(ctx, db, got, now, 120, 3) {
		t.Fatal("progress")
	}
	if healthy(ctx, db, p, now.Add(121*time.Second), 120, 3) || healthy(ctx, db, p, now.Add(-time.Second), 120, 3) {
		t.Fatal("clock")
	}
	p.Errors = 3
	if healthy(ctx, db, p, now, 120, 3) {
		t.Fatal("errors")
	}
	p.Errors = 0
	p.PID = 2147483647
	if healthy(ctx, db, p, now, 120, 3) {
		t.Fatal("fake pid")
	}
}
