package prepare

import (
	"context"
	"encoding/json"
	"errors"
	"github.com/jackc/pgx/v5/pgconn"
	"os"
	"testing"
	"time"
)

// Read only. No acquisition of the writer lock, Hub mutations or model calls.
func TestQueueProbe(t *testing.T) {
	if os.Getenv("NEWS_GO_QUEUE_READ_ONLY") != "1" {
		t.Skip("requires explicit read-only deployment probe")
	}
	ctx, cancel := context.WithTimeout(t.Context(), 20*time.Second)
	defer cancel()
	c := PreparationCycle{Instance: os.Getenv("EDITORIAL_INSTANCE_ID")}
	if c.OpenDatabases(ctx, true) != nil {
		t.Fatal("layout")
	}
	defer c.CloseDatabases()
	if c.Configure(ctx) != nil {
		t.Fatal("configuration")
	}
	task := Task{Instance: c.Instance, Channel: c.Settings.Channel}
	var raw []byte
	if c.Control.QueryRowContext(ctx, `SELECT i.current_revision,r.config FROM editorial_control.instances i JOIN editorial_control.profile_revisions r ON r.instance_id=i.instance_id AND r.revision=i.current_revision WHERE i.instance_id=$1`, c.Instance).Scan(&task.Revision, &raw) != nil {
		t.Fatal("profile")
	}
	var cfg obj
	if json.Unmarshal(raw, &cfg) != nil {
		t.Fatal("decode")
	}
	digest, e := ReadDiagnosticDigest(ctx, c.Events, cfg, c.Exclusions, "")
	if e != nil {
		t.Fatal("digest")
	}
	stats := map[string]int{}
	for _, d := range digest {
		if d.Decision != "new_event" {
			stats["not_new"]++
			continue
		}
		b, e := ReadRegistry(ctx, c.Control, task, d.Source, c.Settings.Sources[d.Source])
		if e != nil {
			stats["binding"]++
			continue
		}
		item, e := ReadSourceInput(ctx, c.Events, b, d, c.Exclusions)
		if e != nil {
			var pg *pgconn.PgError
			if errors.As(e, &pg) {
				t.Fatal("postgres", pg.Code)
			}
			if e != ErrScope {
				t.Fatal("source input")
			}
			var active bool
			if err := c.Events.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM editorial_news.prepare_claims WHERE instance_id=$1 AND observation_id=$2 AND state IN ('claimed','bound','model_started'))`, c.Instance, d.Observation).Scan(&active); err != nil {
				t.Fatal("claim status")
			}
			if active {
				stats["claimed"]++
			} else {
				stats["unavailable"]++
			}
			continue
		}
		if b.InScope(item.Item, time.Now()) {
			stats["eligible"]++
		} else {
			stats["scope"]++
		}
	}
	t.Log("observations", len(digest), stats)
	if stats["binding"] > 0 {
		t.Fatal("binding mismatch")
	}
}
