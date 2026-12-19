package prepare

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"testing"
)

// Recorded model text from an isolated synthetic story. The completion envelope
// is a test double; it does not attest production inference or file signatures.
type parkReplay struct{ calls int }

func (p *parkReplay) Generate(_ context.Context, model, op string, _ []byte, c *Completion) ([]byte, error) {
	if p.calls >= len(operations) || operations[p.calls] != op {
		return nil, Reconcile
	}
	expected := Writer
	if op == "language_review" || op == "verify" {
		expected = Reviewer
	}
	if model != expected {
		return nil, Reconcile
	}
	p.calls++
	responses := map[string]string{
		"draft":           "{\"confidence\":0.9,\"decision\":\"accept\",\"payload\":{\"optional_trailing_segments\":0},\"reason_codes\":[],\"segments\":[{\"evidence_id\":1,\"text\":\"В Петербурге открыли новый сквер на Васильевском острове.\"},{\"evidence_id\":2,\"text\":\"Там установили скамейки и оборудовали дорожки.\"}],\"title\":\"В Петербурге открыли новый сквер на Васильевском острове\"}",
		"language_review": "{\n  \"confidence\": 1.0,\n  \"language\": \"ru\",\n  \"reason_code\": \"RU_CONFIRMED\"\n}",
		"classify":        "{\"relevance\": 0.95, \"decision\": \"accept\", \"reason\": \"Событие в Санкт-Петербурге, соответствует тематике городских новостей и географии канала.\"}",
		"verify":          "{\n  \"issues\": [\n    \"Город в заголовке заметки не совпадает с оригиналом (Санкт-Петербург → Петербург)\",\n    \"Отсутствует упоминание о назначении сквера для посетителей в заметке\"\n  ],\n  \"verified\": false\n}",
		"language":        "{\"language\":\"ru\",\"confidence\":0.99,\"reason_code\":\"RU_CONFIRMED\"}",
	}
	raw := []byte(responses[op])
	*c = Completion{Contract: "opencode-completed-generation-v1", Text: sha(raw), Files: map[string]string{}}
	for _, name := range journalNames {
		c.Files[name] = sha([]byte(name))
	}
	return raw, nil
}

func checkParkReview(t *testing.T, ctx context.Context, db *sql.DB, task Task, makeJournal func() *PGJournal) {
	t.Helper()
	task.Observation = strings.Repeat("f", 64)
	task.Source.ID = "test-park"
	task.Source.Title = "В Петербурге открыли новый сквер"
	task.Source.Text = "В Санкт-Петербурге для посетителей открылся новый сквер на Васильевском острове. На территории сквера установили скамейки и оборудовали дорожки для прогулок."
	task.Source.URL = "https://example.invalid/news/park"
	task.Source.Language = "ru"
	m := task.Source
	if _, e := db.ExecContext(ctx, "INSERT INTO materials VALUES($1,'park','r','extpark',$2,$3,$4,$5)", m.ID, m.URL, m.Title, m.Text, m.Published.Unix()); e != nil {
		t.Fatal(e)
	}
	if _, e := db.ExecContext(ctx, "INSERT INTO jobs VALUES ('edit:main:park:cfg','editpark','park','cfg','edit','queued',0,NULL,0,NULL)"); e != nil {
		t.Fatal(e)
	}
	build := func() *PGJournal {
		j := makeJournal()
		j.Binding = HubBinding{"park", m.ID, "r", "extpark", "cfg", "editpark"}
		j.Store.Replay = func(_ context.Context, _ *sql.Tx, v DraftCommit) error {
			if v.Review.Verified || len(v.Review.Issues) != 2 || len(v.Checks) != 1 || v.Checks[0] != "EDITOR_REVIEW_REQUIRED" {
				return Reconcile
			}
			return nil
		}
		return j
	}
	model := &parkReplay{}
	j := build()
	if err := j.Execute(ctx, model, task); err != nil || j.state != "review_required" || model.calls != 5 {
		t.Fatal("park review", err, j.state, model.calls)
	}
	if err := build().Execute(ctx, model, task); !errors.Is(err, sql.ErrNoRows) || model.calls != 5 {
		t.Fatal("park restart", err, model.calls)
	}
	var n int
	err := db.QueryRowContext(ctx, `SELECT count(*) FROM editorial_news.prepare_claims c
 JOIN drafts d ON d.id=c.draft_id JOIN draft_revisions r ON r.draft_id=d.id AND r.revision=c.draft_revision
 WHERE c.observation_id=$1 AND c.state='review_required' AND c.result->>'publishable'='false'
 AND d.story_id='park' AND d.scheduled_at IS NULL AND r.payload->'checks'->>0='EDITOR_REVIEW_REQUIRED'`, task.Observation).Scan(&n)
	if err != nil || n != 1 {
		t.Fatal("park readback", n, err)
	}
}
