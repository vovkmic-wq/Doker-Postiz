package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"os"
	"strings"
	"testing"
	"time"
)

func TestDisposablePG(t *testing.T) {
	if os.Getenv("NEWS_PREPARE_ISOLATED_PG") != "1" {
		t.Skip("run isolated-pg.sh")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	db, e := sql.Open("pgx", "host=/var/run/postgresql user=postgres dbname=test_prepare_go sslmode=disable")
	if e != nil {
		t.Fatal(e)
	}
	defer db.Close()
	t.Run("grants", func(t *testing.T) { checkLayoutGrants(t, ctx, db) })
	_, e = db.ExecContext(ctx, `CREATE SCHEMA editorial_news;
 CREATE TABLE editorial_news.prepare_claims(instance_id text,observation_id text,claim_id uuid unique,profile_revision text,evidence_sha256 text,state text,error_code text,updated_at timestamptz,primary key(instance_id,observation_id));
 CREATE TABLE editorial_news.prepare_claim_events(instance_id text,observation_id text,claim_id uuid references editorial_news.prepare_claims(claim_id),event_type text,payload jsonb)`)
	if e != nil {
		t.Fatal(e)
	}
	t.Run("diagnostic_digest", func(t *testing.T) { checkDigest(t, ctx, db) })
	t.Run("shared_lock_is_not_leadership", func(t *testing.T) {
		l, err := Acquire(ctx, db)
		if err != nil {
			t.Fatal(err)
		}
		defer l.Close()
		if _, err := l.conn.ExecContext(ctx, "SELECT pg_advisory_unlock_all()"); err != nil {
			t.Fatal(err)
		}
		if _, err := l.conn.ExecContext(ctx, "SELECT pg_advisory_lock_shared(hashtextextended($1,0))", lockName); err != nil {
			t.Fatal(err)
		}
		if !errors.Is(l.Check(ctx), Lost) {
			t.Fatal("shared lock accepted as exclusive leadership")
		}
	})
	a, e := Acquire(ctx, db)
	if e != nil {
		t.Fatal(e)
	}
	defer a.Close()
	t.Run("worker_health", func(t *testing.T) { checkProgress(t, ctx, db, a) })
	if _, e = db.ExecContext(ctx, `CREATE TABLE materials(id text primary key,story_id text,source_id text,external_id text,url text,title text,text text);
 CREATE TABLE drafts(story_id text,channel_id text);
 CREATE TABLE jobs(key text,id text,subject_id text,config_id text,kind text,state text,attempts int,owner text,lease_until integer,error text);
 INSERT INTO materials VALUES ('m','s','r','eid','https://fixture.invalid','title','original');
 INSERT INTO jobs VALUES ('edit:main:s:cfg','j','s','cfg','edit','queued',0,NULL,0,NULL);`); e != nil {
		t.Fatal(e)
	}
	binding := HubBinding{"s", "m", "r", "eid", "cfg", "j"}
	source := Material{Title: "title", Text: "changed", URL: "https://fixture.invalid"}
	if e = ClaimHub(ctx, db, a, binding, source); e != Reconcile {
		t.Fatal("mismatch", e)
	}
	source.Text = "original"
	if e = ClaimHub(ctx, db, a, binding, source); e != nil {
		t.Fatal("claim", e)
	}
	if e = ClaimHub(ctx, db, a, binding, source); e != Unknown {
		t.Fatal("repeated", e)
	}
	tx, e := db.BeginTx(ctx, &sql.TxOptions{ReadOnly: true})
	if e != nil {
		t.Fatal(e)
	}
	if e = CheckWritable(ctx, tx); e != ErrAdmission {
		t.Fatal("read-only", e)
	}
	tx.Rollback()
	if _, e = Acquire(ctx, db); !errors.Is(e, Lost) {
		t.Fatal("two leaders")
	}
	digest := strings.Repeat("a", 64)
	task := Task{Instance: "test", Observation: digest, Revision: "sha256:" + digest, Admission: digest}
	gate := func(ctx context.Context, task Task, f func(json.RawMessage) error) error {
		r, _ := json.Marshal(map[string]any{"profile": "news", "allowed": true, "operation": "new_preparation", "instance_id": "test", "ready_sha256": digest, "snapshot_sha256": digest, "policy_sha256": digest})
		return f(r)
	}
	bad := task
	bad.Admission = strings.Repeat("b", 64)
	if _, e = BeginClaim(ctx, db, a, gate, bad, digest); !errors.Is(e, ErrAdmission) {
		t.Fatal(e)
	}
	id, e := BeginClaim(ctx, db, a, gate, task, digest)
	if e != nil {
		t.Fatal(e)
	}
	// A dispatched termination signal does not prove that the old session
	// has exited and released its advisory lock. Require both before takeover.
	var exited bool
	if e = db.QueryRowContext(ctx, "SELECT pg_terminate_backend($1, 5000)", a.pid).Scan(&exited); e != nil || !exited {
		t.Fatal("previous backend did not exit", e)
	}
	for a.Check(ctx) == nil {
		if ctx.Err() != nil {
			t.Fatal(ctx.Err())
		}
		time.Sleep(time.Millisecond)
	}
	task2 := task
	task2.Observation = strings.Repeat("c", 64)
	if _, e = BeginClaim(ctx, db, a, gate, task2, digest); !errors.Is(e, Lost) {
		t.Fatal(e)
	}
	e = WithLeader(ctx, db, func(b *Leader) error {
		if FenceInterrupted(ctx, db, b, task, id, "bound") != Unknown {
			t.Fatal("mismatched state")
		}
		if e := FenceInterrupted(ctx, db, b, task, id, "claimed"); e != nil {
			t.Fatal(e)
		}
		if FenceInterrupted(ctx, db, b, task, id, "claimed") != Unknown {
			t.Fatal("repeat recovery")
		}
		if _, e := BeginClaim(ctx, db, b, gate, task, digest); !errors.Is(e, sql.ErrNoRows) {
			t.Fatal("duplicate", e)
		}
		var n, m int
		if e := db.QueryRowContext(ctx, "select (select count(*) from editorial_news.prepare_claims where state='blocked_unknown'),(select count(*) from editorial_news.prepare_claim_events)").Scan(&n, &m); e != nil || n != 1 || m != 2 {
			t.Fatal(n, m, e)
		}
		return nil
	})
	if e != nil {
		t.Fatal(e)
	}
	runctx, stop := context.WithCancel(ctx)
	defer stop()
	previous, restarts := 0, 0
	e = Run(runctx, db, 10*time.Millisecond, time.Second, func(c context.Context, l *Leader) error {
		if previous == 0 {
			previous = l.pid
			_, err := db.ExecContext(c, "SELECT pg_terminate_backend($1)", l.pid)
			if err != nil {
				t.Fatal(err)
			}
			return Lost
		}
		if previous == l.pid || ClaimHub(c, db, l, binding, source) != Unknown {
			t.Fatal("unsafe recovery")
		}
		stop()
		return nil
	}, func(e error) {
		if !errors.Is(e, Lost) {
			t.Fatal(e)
		}
		restarts++
	})
	if !errors.Is(e, context.Canceled) || restarts != 1 {
		t.Fatal("restart", e, restarts)
	}
	t.Run("registry_and_history", func(t *testing.T) { checkRegistryAndHistory(t, ctx, db, task) })
}
