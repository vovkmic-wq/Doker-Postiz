package prepare

import (
	"context"
	"database/sql"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func checkQueue(t *testing.T, ctx context.Context, db *sql.DB, task Task, makeJournal func() *PGJournal, exec func(string, ...any)) {
	m, raw := fixture(t)
	m.Published = time.Now().UTC().Truncate(time.Second).Add(-time.Minute)
	task.Observation = strings.Repeat("7", 64)
	page := obj{"contract": "SourceObservation/v1", "instance_id": "test", "source_id": "r", "url": "https://example.invalid/rss", "parser_version": "rss-v1", "cursor": nil, "completeness": "complete", "raw_hash": "sha256:" + strings.Repeat("c", 64), "fetched_at": m.Published.Format(time.RFC3339), "rights": obj{"basis": "permit", "status": "verified", "evidence_hashes": []any{"sha256:" + strings.Repeat("a", 64)}}}
	exec(`INSERT INTO editorial_news.observations VALUES('test','r','queue-event',$1,$2,$3,$4,null,to_timestamp(5),'new_event','summary',true,'[]','queue-ext',$5)`, task.Observation, m.URL, m.Title, m.Published.Unix(), m.Text)
	exec(`INSERT INTO editorial_news.source_poll_events(instance_id,source_id,created_at) VALUES('test','r',to_timestamp(5))`)
	exec(`INSERT INTO editorial_news.source_observations VALUES('test','r',to_timestamp(5),$1,repeat('c',64),$2::jsonb)`, sourceHash(page), string(canon(page)))
	exec(`CREATE TABLE stories(id text PRIMARY KEY,text_hash text UNIQUE,title text,text text,created_at double precision);
 ALTER TABLE materials ADD text_hash text,ADD language text,ADD created_at double precision,ADD UNIQUE(source_id,external_id,text_hash);
 ALTER TABLE jobs ADD due_at double precision,ADD UNIQUE(key)`)
	task.Channel["enabled"] = true
	newJournal := func() *PGJournal {
		j := makeJournal()
		j.Evidence = ""
		j.Revalidate = nil
		j.Store.Now = time.Now
		j.Binding = HubBinding{}
		j.Store.Native["enabled"] = true
		j.Store.Native["type"] = "rss"
		j.Store.Native["purpose"] = "news"
		j.Store.Native["language_hint"] = "ru"
		j.Store.Native["article_url_policy"] = obj{"origin": "https://example.invalid", "path_prefixes": []any{"/news/"}}
		asMap(j.Store.Native["rights"])["verified"] = true
		asMap(j.Store.Native["rights"])["allow_storage"] = true
		j.sourcePolicies = map[string]obj{"r": j.Store.Native}
		if err := j.PlanIngest(ctx, "cfg", "r", "queue-ext", 7); err != nil {
			t.Fatal(err)
		}
		return j
	}
	j := newJournal()
	selectOne := func() (Task, error) {
		probe := newJournal()
		probe.Binding = HubBinding{}
		return probe.SelectNext(ctx, task.Instance, NativeSettings{Channel: task.Channel, Sources: map[string]obj{"r": probe.Store.Native}, ConfigID: "cfg", WindowDays: 7}, "", task.Observation)
	}
	exec("INSERT INTO editorial_control.source_poll_pause_requests VALUES ('test','pending')")
	if _, err := selectOne(); err != sql.ErrNoRows {
		t.Fatal("pause", err)
	}
	exec("UPDATE editorial_control.source_poll_pause_requests SET state='completed' WHERE instance_id='test'")
	if selected, err := selectOne(); err != nil || selected.Observation != task.Observation || selected.Source.Text != m.Text {
		t.Fatal("selection", err)
	}
	entries, e := ReadDiagnosticDigest(ctx, db, j.Store.Binding.Config, "", task.Observation)
	if e != nil || len(entries) != 1 {
		t.Fatal(entries, e)
	}
	bound, e := j.BindCandidate(ctx, task, entries[0], "")
	if e != nil {
		t.Fatal("bind", e)
	}
	if bound.Source.ID != j.Binding.Material || bound.Source.Text != m.Text || bound.Source.Language != "ru" {
		t.Fatal("source mismatch")
	}
	foreign := newJournal()
	if _, err := foreign.BindCandidate(ctx, task, entries[0], ""); err != nil {
		t.Fatal(err)
	}
	foreign.id = "00000000-0000-0000-0000-000000000001"
	foreign.state = "claimed"
	if _, err := foreign.Revalidate(ctx, bound, foreign.Binding); err == nil {
		t.Fatal("missing claim accepted")
	}
	exec("UPDATE editorial_news.observations SET body=body||' Изменение.' WHERE observation_id=$1", task.Observation)
	if _, err := j.Revalidate(ctx, bound, j.Binding); err != Reconcile {
		t.Fatal("changed input", err)
	}
	exec("UPDATE editorial_news.observations SET body=$1 WHERE observation_id=$2", m.Text, task.Observation)
	// Force a job uniqueness failure after the story and material inserts.
	probe := newJournal()
	probe.task = bound
	probe.task.Source.ID = probe.Binding.Material
	probe.state = "claimed"
	probe.index = 2
	probe.Evidence = j.Evidence
	key := "edit:main:" + probe.Binding.Story + ":cfg"
	exec("INSERT INTO jobs(key,id) VALUES($1,'collision')", key)
	if err := claimHub(ctx, db, probe.Store.Leader, probe.Binding, probe.task.Source, probe.ingest); err == nil {
		t.Fatal("collision accepted")
	}
	var residue int
	if err := db.QueryRowContext(ctx, "SELECT (SELECT count(*) FROM stories)+(SELECT count(*) FROM materials WHERE id=$1)", probe.Binding.Material).Scan(&residue); err != nil || residue != 0 {
		t.Fatal("partial ingest", residue, err)
	}
	other := strings.Replace(m.Text, "817", "819", 1)
	exec("INSERT INTO stories VALUES('previous',$1,'other',$2,$3)", textKey(other), other, m.Published.Unix())
	t.Run("cluster_origin", func(t *testing.T) {
		probe := newJournal()
		probe.task = bound
		allowed := func() bool { return probe.clusterAllowed(ctx, "previous", other) }
		if allowed() {
			t.Fatal("missing source permitted")
		}
		exec("INSERT INTO materials(id,story_id,source_id,external_id,url,title,text,text_hash) VALUES('prior','previous','r','prior-ext',$1,'other',$2,$3)", m.URL, other, textKey(other))
		exec("INSERT INTO jobs(key,id,subject_id,config_id,kind) VALUES('edit:main:previous:old','prior-edit','previous','old','edit')")
		if allowed() {
			t.Fatal("previous configuration permitted after removal of fact_use")
		}
		// The guarded scheduler must not create even a cluster intent when
		// the candidate was ingested with a different policy fingerprint.
		denied := newJournal()
		obs := sha([]byte("previous-facts-v1"))
		exec(`INSERT INTO editorial_news.observations VALUES('test','r','former-event',$1,$2,$3,$4,null,to_timestamp(5),'new_event','summary',true,'[]','queue-ext',$5)`, obs, m.URL, m.Title, m.Published.Unix(), m.Text)
		denied.Binding = HubBinding{}
		input, err := denied.SelectNext(ctx, task.Instance, NativeSettings{Channel: task.Channel, Sources: map[string]obj{"r": denied.Store.Native}, ConfigID: "cfg", WindowDays: 7}, "", obs)
		if err != nil {
			t.Fatal("select former source", err)
		}
		fake := &clusterMock{syntheticModel: &syntheticModel{answer: raw}}
		if err := denied.Execute(ctx, fake, input); err != ErrCluster || denied.state != "review_required" || fake.calls != 0 {
			t.Fatal("restricted comparison", err, denied.state, fake.calls)
		}
		if files, err := filepath.Glob(filepath.Join(denied.dir, "cluster-*.intent.json")); err != nil || len(files) != 0 {
			t.Fatal("unexpected cluster intent", files, err)
		}
		exec("UPDATE jobs SET config_id='cfg' WHERE id='prior-edit'")
		if allowed() {
			t.Fatal("changed config_id hides original job key")
		}
		exec("UPDATE jobs SET key='edit:main:previous:cfg' WHERE id='prior-edit'")
		if !allowed() {
			t.Fatal("current RSS binding refused")
		}
		exec("INSERT INTO materials(id,story_id,source_id,text) VALUES('extra','previous','r','other text')")
		if allowed() {
			t.Fatal("ambiguous source permitted")
		}
		exec("DELETE FROM materials WHERE id='extra'")
		policies := probe.sourcePolicies
		probe.sourcePolicies = nil
		if allowed() {
			t.Fatal("absent policy map")
		}
		probe.sourcePolicies = policies
		exec("UPDATE materials SET source_id='former' WHERE id='prior'")
		if allowed() {
			t.Fatal("removed source accepted")
		}
		exec("UPDATE materials SET source_id='r' WHERE id='prior'")
		n := probe.Store.Native
		n["enabled"] = false
		if allowed() {
			t.Fatal("disabled source accepted")
		}
		n["enabled"] = true
		r := asMap(n["rights"])
		r["fact_use"] = obj{}
		if allowed() {
			t.Fatal("fact-only source exposed")
		}
		delete(r, "fact_use")
		r["allow_derivative"] = false
		if allowed() {
			t.Fatal("withdrawn grant")
		}
		r["allow_derivative"] = true
		if !allowed() {
			t.Fatal("current RSS binding not restored")
		}
	})
	for _, tc := range []struct {
		key, state string
		response   []byte
		want       error
	}{
		{"8", "duplicate", []byte(`{"same_event":true,"reason":"same event"}`), ErrDuplicate},
		{"9", "blocked_unknown", nil, Unknown},
		{"6", "review_required", []byte(`{"reason":"missing decision"}`), ErrCluster},
	} {
		observed := strings.Repeat(tc.key, 64)
		exec(`INSERT INTO editorial_news.observations VALUES('test','r',$1,$2,$3,$4,$5,null,to_timestamp(5),'new_event','summary',true,'[]','queue-ext',$6)`, "check-"+tc.key, observed, m.URL, m.Title, m.Published.Unix(), m.Text)
		items, err := ReadDiagnosticDigest(ctx, db, j.Store.Binding.Config, "", observed)
		if err != nil || len(items) != 1 {
			t.Fatal(err)
		}
		testTask := task
		testTask.Observation = observed
		testJournal := newJournal()
		candidate, err := testJournal.BindCandidate(ctx, testTask, items[0], "")
		if err != nil {
			t.Fatal(err)
		}
		fake := &clusterMock{syntheticModel: &syntheticModel{answer: raw}, response: tc.response}
		if err = testJournal.Execute(ctx, fake, candidate); err != tc.want || testJournal.state != tc.state || fake.calls != 1 || fake.count != 2 {
			t.Fatal("cluster", tc.state, testJournal.state, err, fake.calls, fake.count)
		}
		if _, err = newJournal().BindCandidate(ctx, testTask, items[0], ""); err != ErrScope {
			t.Fatal("repeat after cluster", err)
		}
		if err = db.QueryRowContext(ctx, "SELECT count(*) FROM materials WHERE external_id='queue-ext'").Scan(&residue); err != nil || residue != 0 {
			t.Fatal("unexpected material", residue, err)
		}
	}
	model := &clusterMock{syntheticModel: &syntheticModel{answer: raw}, response: []byte(`{"same_event":false,"reason":"different event"}`)}
	if e = j.Execute(ctx, model, bound); e != nil || model.calls != 1 || model.count != 5 || j.state != "completed" {
		t.Fatal("execute", e, j.state, model.count)
	}
	if _, e = newJournal().BindCandidate(ctx, task, entries[0], ""); e != ErrScope {
		t.Fatal("duplicate", e)
	}
	if err := claimHub(ctx, db, probe.Store.Leader, probe.Binding, probe.task.Source, probe.ingest); err != ErrDuplicate {
		t.Fatal("duplicate content", err)
	}
	var n int
	e = db.QueryRowContext(ctx, `SELECT count(*) FROM editorial_news.prepare_claims c
 JOIN public.draft_revisions r ON r.draft_id=c.draft_id AND r.revision=c.draft_revision
 WHERE c.instance_id=$1 AND c.observation_id=$2 AND c.claim_id=$3 AND c.state='completed'
 AND c.evidence_sha256=$4 AND c.draft_revision=1 AND c.result->'publishable'='false'::jsonb`,
		bound.Instance, bound.Observation, j.id, j.Evidence).Scan(&n)
	if e != nil || n != 1 {
		t.Fatal("revision readback", n, e)
	}
	t.Run("selective", func(t *testing.T) {
		c := ordinaryCases()[0]
		obs := strings.Repeat("3", 64)
		exec(`INSERT INTO editorial_news.observations VALUES('test','r','ordinary',$1,'https://example.invalid/news/3',$2,$3,null,to_timestamp(5),'new_event','summary',true,'[]','ordinary-ext',$4)`, obs, c.SourceTitle, m.Published.Unix(), c.Source)
		job := newJournal()
		job.Binding.ExternalID = "ordinary-ext"
		job.SelectiveReview = true
		job.Store.Replay = func(_ context.Context, _ *sql.Tx, v DraftCommit) error {
			if v.Review.Verified || v.Review.Issues != nil || v.Route.Mode != "skipped" {
				return Reconcile
			}
			return nil
		}
		job.Binding = HubBinding{}
		abandoned := sha([]byte("abandoned-before-selective-review"))
		exec(`INSERT INTO editorial_news.observations VALUES('test','r','interrupted',$1,'https://example.invalid/news/9',$2,$3,null,to_timestamp(5),'new_event','summary',true,'[]','interrupted-ext',$4)`, abandoned, c.SourceTitle, m.Published.Unix(), c.Source)
		exec("INSERT INTO editorial_news.prepare_claims(instance_id,observation_id,claim_id,state,profile_revision) VALUES('test',$1,gen_random_uuid(),'model_started',$2)", abandoned, task.Revision)
		if _, err := selectOne(); err != Reconcile {
			t.Fatal("interrupted", err)
		}
		fencer := newJournal()
		if err := fencer.fenceAbandoned(ctx, "test"); err != nil {
			t.Fatal("recover", err)
		}
		if err := fencer.fenceAbandoned(ctx, "test"); err != Reconcile {
			t.Fatal("double recovery", err)
		}
		var count int
		if err := db.QueryRowContext(ctx, `SELECT count(*) FROM editorial_news.prepare_claims c JOIN editorial_news.prepare_claim_events e USING(claim_id)
		WHERE c.observation_id=$1 AND c.state='blocked_unknown' AND e.event_type='blocked_unknown'`, abandoned).Scan(&count); err != nil || count != 1 {
			t.Fatal("unknown history", count, err)
		}
		if entries, e := ReadDiagnosticDigest(ctx, db, job.Store.Binding.Config, "", abandoned); e != nil || len(entries) != 0 {
			t.Fatal("interrupted observation selected", e)
		}
		current, err := job.SelectNext(ctx, task.Instance, NativeSettings{Channel: task.Channel, Sources: map[string]obj{"r": job.Store.Native}, ConfigID: "cfg", WindowDays: 7}, "", obs)
		if err != nil {
			t.Fatal(err)
		}
		answer := Raw{Title: c.Title, Decision: "accept", Confidence: 0.99, Reasons: []string{}, Payload: map[string]int{}, Segments: []Segment{{c.First, 1}, {c.Second, 2}}}
		model := &syntheticModel{answer: answer}
		if err = job.Execute(ctx, model, current); err != nil || model.count != 3 {
			t.Fatal("optional", err, model.count)
		}
		err = db.QueryRowContext(ctx, `SELECT count(*) FROM editorial_news.prepare_claims c
 JOIN public.draft_revisions r ON r.draft_id=c.draft_id AND r.revision=c.draft_revision
 WHERE c.claim_id=$1 AND c.state='completed' AND c.result->'publishable'='false'::jsonb
 AND c.result->'review_route'=r.payload::jsonb->'review_route'
 AND c.result->'review_route'->>'mode'='skipped' AND c.result->'review_route'->>'reason'='two_equivalent_facts'`, job.id).Scan(&n)
		if err != nil || n != 1 {
			t.Fatal("route readback", n, err)
		}
	})
	t.Run("reserve_manual", func(t *testing.T) {
		t.Setenv("NEWS_MINISTRAL", "reserve")
		c := reviewCase{SourceTitle: "Железнодорожное сообщение в Петербурге", Title: "В город прибыл поезд", First: "В город прибыл пассажирский поезд.", Second: "Состав останется на станции до утра.", Anchor1: "Пассажирский поезд прибыл в город.", Anchor2: "Состав останется на станции до вечера."}
		c.Source = c.Anchor1 + " " + c.Anchor2
		obs := sha([]byte("reserve-manual"))
		exec(`INSERT INTO editorial_news.observations VALUES('test','r','reserve',$1,'https://example.invalid/news/49',$2,$3,null,to_timestamp(5),'new_event','summary',true,'[]','reserve-ext',$4)`, obs, c.SourceTitle, m.Published.Unix(), c.Source)
		job := newJournal()
		job.SelectiveReview = true
		job.Binding = HubBinding{}
		job.Store.Replay = func(_ context.Context, _ *sql.Tx, v DraftCommit) error {
			if v.Route.Mode != "manual" || v.Review.Verified || v.Review.Issues != nil {
				return Reconcile
			}
			return nil
		}
		current, err := job.SelectNext(ctx, task.Instance, NativeSettings{Channel: task.Channel, Sources: map[string]obj{"r": job.Store.Native}, ConfigID: "cfg", WindowDays: 7}, "", obs)
		if err != nil {
			t.Fatal(err)
		}
		model := &syntheticModel{answer: Raw{Title: c.Title, Decision: "accept", Confidence: 0.99, Reasons: []string{}, Payload: map[string]int{}, Segments: []Segment{{c.First, 1}, {c.Second, 2}}}}
		if err = job.Execute(ctx, model, current); err != nil || model.count != 3 {
			t.Fatal(err, model.count)
		}
		err = db.QueryRowContext(ctx, `SELECT count(*) FROM editorial_news.prepare_claims c JOIN public.draft_revisions r ON r.draft_id=c.draft_id AND r.revision=c.draft_revision WHERE c.claim_id=$1 AND c.state='review_required' AND c.result->'publishable'='false'::jsonb AND c.result->'review_route'=r.payload::jsonb->'review_route' AND c.result->'review_route'->>'mode'='manual' AND c.result->'checks'->>0='EDITOR_REVIEW_REQUIRED'`, job.id).Scan(&n)
		if err != nil || n != 1 {
			t.Fatal("manual", n, err)
		}
	})
	t.Run("v3_repair_without_reviewer", func(t *testing.T) {
		obs := sha([]byte("v3-forecast"))
		exec(`INSERT INTO editorial_news.observations VALUES('test','r','weather',$1,'https://example.invalid/news/47',$2,$3,null,to_timestamp(5),'new_event','summary',true,'[]','weather-ext',$4)`, obs, "Разгар зимы — в Петербурге потеплеет до +5 градусов", m.Published.Unix(), "Синоптики обещают дожди.")
		job := newJournal()
		job.SelectiveReview = true
		job.Binding = HubBinding{}
		current, err := job.SelectNext(ctx, task.Instance, NativeSettings{Channel: task.Channel, Sources: map[string]obj{"r": job.Store.Native}, ConfigID: "cfg", WindowDays: 7}, "", obs)
		if err != nil {
			t.Fatal(err)
		}
		root := t.TempDir()
		for _, path := range []string{"data/opencode-requests", "prompts"} {
			if err := os.MkdirAll(filepath.Join(root, path), 0700); err != nil {
				t.Fatal(err)
			}
		}
		for _, name := range []string{"NEWS_RU_CLASSIFY_V12.md", "NEWS_RU_DRAFT_V18.md", "NEWS_RU_VERIFY_V18.md"} {
			b, e := os.ReadFile("../../profiles/prompts/" + name)
			if e != nil || os.WriteFile(filepath.Join(root, "prompts", name), b, 0600) != nil {
				t.Fatal("prompts", e)
			}
		}
		c, e := NewOpenCode(root, "/synthetic", "http://127.0.0.1:4108", "fixture", "fixture", job.Store.Leader)
		if e != nil {
			t.Fatal(e)
		}
		c.v3, c.numericEvidence, c.linked = true, true, true
		srv := mockV3Service(Raw{Title: "В Петербурге ожидается до +6 градусов", Decision: "accept", Confidence: .95, Reasons: []string{}, Payload: map[string]int{}, Segments: []Segment{{"Синоптики прогнозируют дожди в Санкт-Петербурге.", 1}}, Links: [][]int{{1}}})
		defer srv.Close()
		c.base = srv.URL
		if err := job.Execute(ctx, c, current); err != nil {
			t.Fatal(err, job.state)
		}
		var count int
		err = db.QueryRowContext(ctx, `SELECT count(*) FROM editorial_news.prepare_claims c
 JOIN public.draft_revisions r ON r.draft_id=c.draft_id AND r.revision=c.draft_revision
 WHERE c.claim_id=$1 AND c.state='completed' AND c.result->'publishable'='false'::jsonb
 AND c.result->'review_route'=r.payload::jsonb->'review_route' AND c.result->>'editorial_status'='WARNING'
 AND c.result->'review_route'->>'mode'='skipped' AND c.result->'review_route'->>'reason' LIKE 'selective-v3:repair:%'`, job.id).Scan(&count)
		if err != nil || count != 1 {
			t.Fatal("v3 readback", count, err)
		}
	})
}
