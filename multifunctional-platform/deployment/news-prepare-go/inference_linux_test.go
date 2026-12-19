package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"os"
	"reflect"
	"testing"
	"time"
)

// Opt-in extension to TestDisposablePG. No external senders or production DSN.
func checkNativeInference(t *testing.T, db *sql.DB, task Task, makeJournal func() *PGJournal) {
	ctx, cancel := context.WithTimeout(context.Background(), 45*time.Minute)
	defer cancel()
	var dbName string
	if db.QueryRowContext(ctx, "SELECT current_database()").Scan(&dbName) != nil || dbName != "test_prepare_go" {
		t.Fatal("not disposable")
	}
	a, e := RuntimeAuthority()
	if e != nil {
		t.Fatal(e)
	}
	task.Instance = os.Getenv("EDITORIAL_INSTANCE_ID")
	task.Source = Material{ID: "demo-library", Title: "В Петербурге открыли библиотеку", Text: "В Петербурге начала работу новая районная библиотека. Для читателей подготовили два зала с книгами.", Language: "ru", URL: "https://example.invalid/news/library", Published: time.Now().UTC().Truncate(time.Second)}
	task.Observation = sha(canon(task.Source))
	task.Admission, e = a.ActiveReady(ctx)
	if e != nil {
		t.Fatal(e)
	}
	exec := func(q string, args ...any) {
		if _, e := db.ExecContext(ctx, q, args...); e != nil {
			t.Fatal(e)
		}
	}
	exec("INSERT INTO editorial_control.instances SELECT $1,current_revision FROM editorial_control.instances WHERE instance_id='test'", task.Instance)
	exec("INSERT INTO editorial_control.profile_revisions SELECT $1,revision,jsonb_set(config,'{instance_id}',to_jsonb($1::text)) FROM editorial_control.profile_revisions WHERE instance_id='test'", task.Instance)
	exec("INSERT INTO editorial_control.profile_activation_state SELECT $1,profile_revision,state,activation_revision,source_ids,plan_sha256 FROM editorial_control.profile_activation_state WHERE instance_id='test'", task.Instance)
	m := task.Source
	exec("INSERT INTO materials VALUES($1,'library','r','extlib',$2,$3,$4,$5)", m.ID, m.URL, m.Title, m.Text, m.Published.Unix())
	exec("INSERT INTO jobs VALUES ('edit:main:library:cfg','editlib','library','cfg','edit','queued',0,NULL,0,NULL)")
	j := makeJournal()
	j.Root = "/probe/claims"
	j.Binding = HubBinding{"library", m.ID, "r", "extlib", "cfg", "editlib"}
	j.Store.Now = time.Now
	j.Store.Binding, e = ReadRegistry(ctx, db, task, "r", j.Store.Native)
	if e != nil {
		t.Fatal(e)
	}
	j.ActiveReady = a.ActiveReady
	seen := map[string]bool{}
	j.Store.Gate = func(ctx context.Context, t Task, commit func(json.RawMessage) error) error {
		return a.WithReceipt(ctx, t, func(r json.RawMessage) error { seen[t.Admission] = true; return commit(r) })
	}
	j.Evidence = task.Observation
	j.Revalidate = func(ctx context.Context, t Task, b HubBinding) (string, error) {
		var title, body, url string
		err := db.QueryRowContext(ctx, "SELECT title,text,url FROM materials WHERE id=$1 AND story_id=$2", b.Material, b.Story).Scan(&title, &body, &url)
		if err != nil || title != m.Title || body != m.Text || url != m.URL {
			return "", Reconcile
		}
		return sha(canon(t.Source)), nil
	}
	data, e := os.ReadFile("/runtime/data/opencode-runtime/access.json")
	var access struct{ Password string }
	if e != nil || json.Unmarshal(data, &access) != nil || access.Password == "" {
		t.Fatal("access")
	}
	client, e := NewOpenCode("/probe", "/runtime/data/opencode-runtime", "http://127.0.0.1:4108", "opencode", access.Password, j.Store.Leader)
	if e != nil {
		t.Fatal(e)
	}
	calls := &capturedCalls{client: client}
	j.Store.Replay = calls.replay
	if e = j.Execute(ctx, calls, task); e != nil {
		t.Fatal("execution", e, j.state, len(calls.rows))
	}
	if len(calls.rows) != 5 || len(seen) < 2 {
		t.Fatal("incomplete", len(calls.rows), j.state, len(seen))
	}
	var n int
	e = db.QueryRowContext(ctx, `SELECT count(*) FROM editorial_news.prepare_claims c JOIN drafts d ON d.id=c.draft_id
 JOIN draft_revisions r ON r.draft_id=d.id AND r.revision=c.draft_revision
 WHERE c.observation_id=$1 AND c.state=$2 AND c.result->>'publishable'='false' AND d.scheduled_at IS NULL`, task.Observation, j.state).Scan(&n)
	if e != nil || n != 1 {
		t.Fatal("readback", e, n)
	}
	next := &PGJournal{Events: db, Store: j.Store, Binding: j.Binding, Root: j.Root, Evidence: j.Evidence, Revalidate: j.Revalidate, ActiveReady: j.ActiveReady}
	task.Admission, e = a.ActiveReady(ctx)
	if e != nil {
		t.Fatal(e)
	}
	if e = next.Execute(ctx, calls, task); !errors.Is(e, sql.ErrNoRows) || len(calls.rows) != 5 {
		t.Fatal("restart", e)
	}
	t.Log("verified", j.state, "revisions", n, "generations", len(seen), "calls", len(calls.rows))
}

type capturedCall struct {
	model, op  string
	input, raw []byte
	proof      Completion
}
type capturedCalls struct {
	client *OpenCode
	rows   []capturedCall
}

func (c *capturedCalls) Generate(ctx context.Context, model, op string, input []byte, p *Completion) ([]byte, error) {
	if len(c.rows) >= len(operations) || op != operations[len(c.rows)] {
		return nil, Reconcile
	}
	r, e := c.client.Generate(ctx, model, op, input, p)
	if e == nil {
		c.rows = append(c.rows, capturedCall{model, op, input, r, *p})
	}
	return r, e
}
func (c *capturedCalls) replay(ctx context.Context, tx *sql.Tx, d DraftCommit) error {
	if len(c.rows) != 5 {
		return Reconcile
	}
	for _, r := range c.rows {
		b, e := c.client.Replay(r.model, r.op, r.input, r.proof)
		if e != nil || string(b) != string(r.raw) {
			return Reconcile
		}
	}
	var raw Raw
	var review Review
	if !strictObject(c.rows[3].raw, &raw) || !strictObject(c.rows[4].raw, &review) || !reflect.DeepEqual(raw, d.Answer) || !reflect.DeepEqual(review, d.Review) {
		return Reconcile
	}
	return ctx.Err()
}
