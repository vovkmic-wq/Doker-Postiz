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

func checkRegistryAndHistory(t *testing.T, ctx context.Context, db *sql.DB, task Task) {
	_, e := db.ExecContext(ctx, `
 CREATE SCHEMA editorial_control;
 CREATE TABLE editorial_control.instances(instance_id text,current_revision text);
 CREATE TABLE editorial_control.profile_revisions(instance_id text,revision text,config jsonb);
 CREATE TABLE editorial_control.profile_activation_state(instance_id text,profile_revision text,state text,activation_revision integer,source_ids jsonb,plan_sha256 text);
 CREATE TABLE editorial_control.source_poll_pause_requests(instance_id text,state text);
 ALTER TABLE public.materials ADD COLUMN published_at double precision;
 ALTER TABLE public.drafts ADD COLUMN id text PRIMARY KEY,ADD COLUMN revision integer,ADD COLUMN state text,ADD COLUMN current json,ADD COLUMN config_id text,ADD COLUMN scheduled_at double precision,ADD COLUMN commercial boolean,ADD UNIQUE(channel_id,story_id);
 CREATE TABLE public.draft_revisions(id text PRIMARY KEY,draft_id text REFERENCES public.drafts(id),revision integer,payload json,config_id text, UNIQUE(draft_id,revision));
 CREATE TABLE public.audit_events(id text PRIMARY KEY,actor text,action text,entity text,details json,at double precision);`)
	if e != nil {
		t.Fatal(e)
	}
	m, raw := fixture(t)
	m.Language = "mixed"
	digest := strings.Repeat("a", 64)
	topic := []any{"Петербурге"}
	cfg := obj{"profile": "news", "instance_id": "test", "state": "paused", "pipeline": obj{"translation": "none"}, "freshness": obj{"max_publish_age_seconds": 7200}, "topics": obj{"languages": []string{"ru"}, "include": topic, "exclude": []string{"спорт"}, "places": topic}, "sources": []obj{{"source_id": "r", "url": "https://example.invalid/rss", "rights": obj{"basis": "permit", "status": "verified", "evidence_hashes": []string{digest}, "allowed_uses": []string{"summary"}}}}}
	task.Channel = obj{"include_topics": topic, "exclude_topics": []any{"спорт"}, "publication": obj{"mode": "review"}}
	native := obj{"id": "r", "endpoint": "https://example.invalid/rss", "channel_ids": []any{"main"}, "rights": obj{"allow_derivative": true, "evidence_ref": "sha256:" + digest}}
	exec := func(q string, a ...any) {
		if _, e := db.ExecContext(ctx, q, a...); e != nil {
			t.Fatal(e)
		}
	}
	exec("INSERT INTO editorial_control.instances VALUES ('test',$1)", task.Revision)
	exec("INSERT INTO editorial_control.profile_revisions VALUES ('test',$1,$2::jsonb)", task.Revision, string(canon(cfg)))
	exec(`INSERT INTO editorial_control.profile_activation_state VALUES ('test',$1,'polling',1,'["r"]',$2)`, task.Revision, digest)
	registry, e := ReadRegistry(ctx, db, task, "r", native)
	if e != nil || !registry.InScope(m, m.Published.Add(time.Minute)) || registry.InScope(m, m.Published.Add(2*time.Hour)) {
		t.Fatal("scope", e)
	}
	bad := m
	bad.Text = "Заседание в Лондоне."
	if registry.InScope(bad, m.Published.Add(time.Minute)) {
		t.Fatal("geography")
	}
	bad = m
	bad.Text += " Спорт."
	if registry.InScope(bad, m.Published.Add(time.Minute)) {
		t.Fatal("excluded")
	}
	exec("INSERT INTO editorial_control.source_poll_pause_requests VALUES ('test','pending')")
	if _, e = ReadRegistry(ctx, db, task, "r", native); !errors.Is(e, sql.ErrNoRows) {
		t.Fatal("pending pause", e)
	}
	binding := HubBinding{"story", m.ID, "r", "ext", "cfg", "edit2"}
	exec(`INSERT INTO materials VALUES($1,'story','r','ext',$2,$3,$4,$5)`, m.ID, m.URL, m.Title, m.Text, m.Published.Unix())
	exec(`INSERT INTO jobs VALUES ('edit:main:story:cfg','edit2','story','cfg','edit','queued',0,NULL,0,NULL)`)
	l, e := Acquire(ctx, db)
	if e != nil {
		t.Fatal(e)
	}
	defer l.Close()
	if e = ClaimHub(ctx, db, l, binding, m); e != nil {
		t.Fatal(e)
	}
	d, e := Project(m, raw)
	if e != nil {
		t.Fatal(e)
	}
	commit := DraftCommit{binding, m, raw, d, Review{true, []string{}}, []string{}, ReviewRoute{}}
	replay := func(_ context.Context, _ *sql.Tx, v DraftCommit) error {
		if !v.Review.Verified || len(v.Review.Issues) > 0 || v.Draft.Body != d.Body {
			return Reconcile
		}
		return nil
	}
	task.Source = m
	guard := func(_ context.Context, t Task, f func(json.RawMessage) error) error {
		return f(canon(obj{"allowed": true, "operation": "new_preparation", "instance_id": t.Instance, "profile": "news", "ready_sha256": digest, "policy_sha256": digest, "snapshot_sha256": digest}))
	}
	store := RevisionStore{db, db, l, registry, native, guard, nil, func() time.Time { return m.Published.Add(time.Minute) }}
	if _, e = store.StoreRevision(ctx, task, commit); e != ErrScope {
		t.Fatal("missing replay")
	}
	store.Replay = replay
	if _, e = store.StoreRevision(ctx, task, commit); e != ErrScope {
		t.Fatal("paused", e)
	}
	exec("UPDATE editorial_control.source_poll_pause_requests SET state='completed'")
	broken := commit
	broken.Binding.Job = "not-ours"
	if _, e = store.StoreRevision(ctx, task, broken); e != Unknown {
		t.Fatal("missing job", e)
	}
	var n int
	check := func(expected int) {
		if e := db.QueryRowContext(ctx, `SELECT (SELECT count(*) FROM drafts)+(SELECT count(*) FROM draft_revisions)+(SELECT count(*) FROM audit_events)`).Scan(&n); e != nil || n != expected {
			t.Fatal(n, e)
		}
	}
	check(0)
	store.Replay = func(_ context.Context, _ *sql.Tx, v DraftCommit) error {
		exec("UPDATE editorial_control.profile_activation_state SET activation_revision=2")
		return nil
	}
	if _, e = store.StoreRevision(ctx, task, commit); e != ErrScope {
		t.Fatal("activation changed", e)
	}
	check(0)
	store.Replay = replay
	store.Binding, e = ReadRegistry(ctx, db, task, "r", native)
	if e != nil {
		t.Fatal(e)
	}
	receipt, e := store.StoreRevision(ctx, task, commit)
	if e != nil || receipt.Publishable || receipt.Revision != 1 || receipt.Digest != "f545e7ac6968883526722ef311a3f52a9d95435c6436d68193fd56d7d5cb9e9a" {
		t.Fatal(receipt, e)
	}
	check(3)
	if _, e = store.StoreRevision(ctx, task, commit); e != Reconcile {
		t.Fatal("duplicate", e)
	}
	check(3)
	exec(`ALTER TABLE editorial_news.prepare_claims ADD COLUMN story_id text, ADD COLUMN material_id text, ADD COLUMN hub_job_id text, ADD COLUMN draft_id text, ADD COLUMN draft_revision integer, ADD COLUMN draft_sha256 text, ADD COLUMN result jsonb`)
	task.Observation = strings.Repeat("d", 64)
	task.Channel["quality"] = obj{"min_relevance": 0.8}
	task.Source.ID = "new-material"
	exec(`INSERT INTO materials VALUES($1,'story3','r','ext3',$2,$3,$4,$5)`, task.Source.ID, m.URL, m.Title, m.Text, m.Published.Unix())
	exec(`INSERT INTO jobs VALUES ('edit:main:story3:cfg','edit3','story3','cfg','edit','queued',0,NULL,0,NULL)`)
	makeJournal := func() *PGJournal {
		root := t.TempDir()
		if e := os.Chmod(root, 0700); e != nil {
			t.Fatal(e)
		}
		return &PGJournal{Events: db, Store: store, Binding: HubBinding{"story3", task.Source.ID, "r", "ext3", "cfg", "edit3"}, Root: root, Evidence: digest,
			Revalidate:  func(context.Context, Task, HubBinding) (string, error) { return digest, nil },
			ActiveReady: func(context.Context) (string, error) { return digest, nil }}
	}
	model := &syntheticModel{answer: raw}
	j := makeJournal()
	if e = j.Execute(ctx, model, task); e != nil || j.state != "completed" || model.count != 5 {
		t.Fatal("journal", j.state, e, model.count)
	}
	check(6)
	if e = makeJournal().Execute(ctx, model, task); !errors.Is(e, sql.ErrNoRows) || model.count != 5 {
		t.Fatal("repeated model", e)
	}
	task.Observation = strings.Repeat("e", 64)
	model.lost = true
	j = makeJournal()
	if e = j.Execute(ctx, model, task); e != Unknown || j.state != "blocked_unknown" || model.count != 6 {
		t.Fatal("timeout", e, j.state)
	}
	if e = makeJournal().Execute(ctx, model, task); !errors.Is(e, sql.ErrNoRows) || model.count != 6 {
		t.Fatal("retry timeout", e)
	}
	check(6)
	t.Run("recorded_park_review", func(t *testing.T) {
		checkParkReview(t, ctx, db, task, makeJournal)
	})
	t.Run("persist_rejection", func(t *testing.T) {
		probe := task
		probe.Observation = sha([]byte("test-reject-before-revision"))
		j := makeJournal()
		id, e := j.Claim(ctx, probe)
		if e != nil {
			t.Fatal(e)
		}
		if e = j.RejectDraft(ctx, id, "untrusted response"); e != Reconcile {
			t.Fatal(e)
		}
		if e = j.RejectDraft(ctx, id, quoteErr.Error()); e != nil {
			t.Fatal(e)
		}
		var count int
		e = db.QueryRowContext(ctx, `SELECT count(*) FROM editorial_news.prepare_claims c
		JOIN editorial_news.prepare_claim_events e USING(claim_id)
		WHERE c.claim_id=$1 AND c.state='review_required' AND e.event_type=c.state
		AND c.draft_id IS NULL AND c.error_code=$2 AND e.payload->>'error_code'=$2
		AND c.result->>'error_code'=$2 AND c.result->>'publishable'='false'`, id, quoteErr.Error()).Scan(&count)
		if e != nil || count != 1 {
			t.Fatal("missing rejection", count, e)
		}
	})
	t.Run("queue_to_revision", func(t *testing.T) { checkQueue(t, ctx, db, task, makeJournal, exec) })
	if os.Getenv("NEWS_GO_ISOLATED_INFERENCE") == "1" {
		t.Run("isolated_inference", func(t *testing.T) {
			checkNativeInference(t, db, task, makeJournal)
		})
	}
}

type syntheticModel struct {
	answer Raw
	count  int
	lost   bool
}

func (s *syntheticModel) Generate(_ context.Context, model, op string, _ []byte, c *Completion) ([]byte, error) {
	s.count++
	if s.lost {
		return nil, context.DeadlineExceeded
	}
	mock := journal{raw: canon(s.answer), history: []string{"intent " + op}}
	b, e := mock.Generate(context.Background(), model, op, nil, c)
	*c = Completion{Contract: "opencode-completed-generation-v1", Text: sha(b), Files: map[string]string{}}
	for _, name := range journalNames {
		c.Files[name] = sha([]byte(name))
	}
	return b, e
}
