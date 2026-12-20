package prepare

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestFactPermission(t *testing.T) {
	h := strings.Repeat("a", 64)
	ref := "sha256:" + h
	permit := obj{"contract": "facts-v1", "evidence_ref": ref, "automatic_read": true, "ai_processing": true, "original_report": true}
	r := obj{"fact_use": permit, "allow_storage": true, "verified": true, "allow_derivative": true, "allow_reprint": false, "evidence_ref": ref}
	n := obj{"rights": r, "enabled": true, "id": "local", "endpoint": "https://example.org/rss"}
	b := RegistryBinding{Source: "local", Endpoint: "https://example.org/rss", SourceConfig: obj{"source_id": "local", "url": "https://example.org/rss", "rights": obj{"status": "verified", "evidence_hashes": []any{h}, "allowed_uses": []any{"summary"}}}}
	if !factPermission(b, n) {
		t.Fatal("no reprint required")
	}
	for _, key := range []string{"ai_processing", "automatic_read", "original_report"} {
		permit[key] = false
		if factPermission(b, n) {
			t.Fatal(key)
		}
		permit[key] = true
	}
	for _, key := range []string{"verified", "allow_storage", "allow_derivative"} {
		r[key] = false
		if factPermission(b, n) {
			t.Fatal(key)
		}
		r[key] = true
	}
	permit["evidence_ref"] = "sha256:" + strings.Repeat("b", 64)
	if factPermission(b, n) {
		t.Fatal("wrong proof")
	}
	delete(r, "fact_use")
	if factPermission(b, n) {
		t.Fatal("summary alone")
	}
}

func TestFactRequest(t *testing.T) {
	m := Material{ID: "test", Title: "О работе перевозчика", Text: "В Петербурге 20 декабря перевозчики временно не откроют 3 маршрута. В Выборге запустили 2 автобуса.", Published: time.Now(), URL: "https://example.org/a", Language: "ru"}
	f := extractFacts(m)
	if !f.validFor(m) || len(f.rows) != 2 {
		t.Fatal(f.rows)
	}
	row := f.rows["1"]
	if row["event"] != "откроют" || row["time"] != "20 декабря" || row["place"] != "В Петербурге" || row["qualifier"] != "временно не" || row["participant_or_context"] != "перевозчики" || row["object_or_context"] != "3 маршрута" {
		t.Fatal(row)
	}
	channel := obj{"id": "main"}
	parts, _ := Numbered(m.Text)
	c := OpenCode{linked: true, v3: true, copyRewrite: true, legacyDraft: "draft", numericEvidence: true, prompts: map[string]string{"classify": "classify", "draft": "draft"}, facts: f}
	raw := obj{"id": m.ID, "title": m.Title, "text": m.Text, "url": m.URL}
	inputs := map[string]obj{
		"language": {"text": m.Text, "title": m.Title, "expected_language": "ru", "parser_signal": "ru"},
		"classify": {"materials": []obj{raw}, "channel": channel},
		"draft":    selectiveDraftContext(m, parts, channel),
		"repair":   {"failure": "NEWS_RU_SENTENCE_COPIED", "original": m.Text, "sentence": obj{"text": m.Text, "evidence_id": 1}, "support": []Support{{1, m.Text}}},
	}
	for op, item := range inputs {
		prompt, e := c.renderRequest(Writer, op, canon(item))
		if e != nil || !strings.Contains(prompt, "3 маршрута") || !strings.Contains(prompt, "временно не") || strings.Contains(prompt, m.Title) || strings.Contains(prompt, "В Петербурге 20 декабря") || strings.Contains(prompt, m.URL) {
			t.Fatal(op, e, prompt)
		}
		again, e := c.renderRequest(Writer, op, canon(item))
		if op == "draft" && !strings.Contains(prompt, "[[1],[2]]") {
			t.Fatal("missing evidence format")
		}
		if e != nil || prompt != again {
			t.Fatal("unstable", op)
		}
		if op == "repair" && strings.Contains(prompt, "2 автобуса") {
			t.Fatal("neighbor")
		}
	}
	inputs["draft"]["evidence_format"] = m.Text
	if _, e := c.renderRequest(Writer, "draft", canon(inputs["draft"])); e == nil {
		t.Fatal("untrusted evidence hint")
	}
	raw["url"] = "https://example.org/b"
	if _, e := c.renderRequest(Writer, "classify", canon(inputs["classify"])); e == nil {
		t.Fatal("wrong source")
	}
	if _, e := c.renderRequest(Writer, "cluster", canon(obj{"material": m.Text, "candidate": m.Title})); e == nil {
		t.Fatal("unapproved second source")
	}
}

func TestInboxFactSingleReference(t *testing.T) {
	h := strings.Repeat("c", 64)
	grant := obj{"contract": "facts-v1", "automatic_read": true, "ai_processing": true, "original_report": true}
	rights := obj{"fact_use": grant, "verified": true, "allow_storage": true, "allow_derivative": true, "evidence_ref": "sha256:" + h}
	for _, kind := range []string{"telegram", "max"} {
		url := map[string]string{"telegram": "https://t.me/daily", "max": "https://max.ru/daily"}[kind]
		n := obj{"type": kind, "id": "daily", "endpoint": url, "enabled": true, "rights": rights}
		reader := obj{"contract": "news-ingest-v1", "automatic_read": true, "storage": true, "evidence_hash": h}
		reg := obj{"kind": kind, "source_id": "daily", "url": url, "inbox_reader": reader, "rights": obj{"status": "verified", "allowed_uses": []any{"summary"}, "evidence_hashes": []any{h}}}
		b := RegistryBinding{Source: "daily", Endpoint: url, SourceConfig: reg}
		if !factPermission(b, n) {
			t.Fatal(kind, "single verified reference")
		}
		for _, bad := range []any{nil, "sha256:" + strings.Repeat("b", 64), []string{h}} {
			grant["evidence_ref"] = bad
			if factPermission(b, n) {
				t.Fatal(kind, "conflicting reference")
			}
		}
		delete(grant, "evidence_ref")
		grant["other"] = true
		if factPermission(b, n) {
			t.Fatal(kind, "unknown flag")
		}
		delete(grant, "other")
		for k, bad := range (obj{"automatic_read": false, "storage": false, "contract": "other", "evidence_hash": strings.Repeat("b", 64)}) {
			old := reader[k]
			reader[k] = bad
			if factPermission(b, n) {
				t.Fatal(kind, k)
			}
			reader[k] = old
		}
		delete(reg, "inbox_reader")
		if factPermission(b, n) {
			t.Fatal(kind, "missing reader")
		}
	}
}

func TestFactStatementPunctuation(t *testing.T) {
	m := Material{Text: "В Петербурге временно не откроют 3 маршрута!"}
	f := extractFacts(m)
	if !f.validFor(m) || f.rows["1"]["qualifier"] != "временно не" || f.rows["1"]["object_or_context"] != "3 маршрута" {
		t.Fatal("lost fact or qualifier")
	}
	for _, end := range []string{"?", "?!", "!?", "!!", "! Возможно.", "! Если откроют мост."} {
		m.Text = "В Петербурге открыли музей" + end
		if extractFacts(m).validFor(m) {
			t.Fatal(end)
		}
	}
}

func TestFactUnsupported(t *testing.T) {
	for _, s := range []string{"В Петербурге открыли музей. Это не подтверждено.", "В Выборге откроют музей, если готов проект.", "В Петербурге закрыли мост и открыли музей.", "В Выборге открыли стройку"} {
		m := Material{Text: s}
		if extractFacts(m).validFor(m) {
			t.Fatal(s)
		}
	}
}

func TestFactReviewBeforeGeneration(t *testing.T) {
	m := Material{Text: "Неясное сообщение.", Published: time.Now()}
	j := &journal{}
	c := &OpenCode{facts: extractFacts(m)}
	w := Worker{j, j, c, time.Now}
	err := w.Prepare(context.Background(), Task{Instance: "test", Observation: "a", Admission: "b", Revision: "c", Source: m})
	if err != nil || !j.claimed || j.rejection != factsUnavailable || len(j.history) != 0 {
		t.Fatal(err, j.rejection, j.history)
	}
}

func TestFactEvidenceSurvivesProjection(t *testing.T) {
	m := Material{ID: "test", URL: "https://example.org/a", Text: "В Выборге запустили 2 автобуса.", Published: time.Now()}
	if !extractFacts(m).validFor(m) {
		t.Fatal("missing fact")
	}
	a := Raw{Title: "В Выборге запустили автобусы", Decision: "accept", Reasons: []string{}, Payload: map[string]int{}, Confidence: .95, Links: [][]int{{1}}, Segments: []Segment{{"В Выборге начали курсировать 2 автобуса.", 1}}}
	d, e := projectCurrent(m, a, true)
	if e != nil || d.Support[0][0].Quote != m.Text || !strings.Contains(d.Body, m.URL) {
		t.Fatal(e, d)
	}
	a.Segments[0].Text = "В Выборге начали курсировать 5 автобусов."
	if _, e := projectCurrent(m, a, true); e == nil {
		t.Fatal("changed number accepted")
	}
}

func TestFactRequestAndOfflineReplay(t *testing.T) {
	m := Material{ID: "test", URL: "https://example.org/a", Published: time.Now(), Title: "Изменения в работе перевозчика", Text: "В Выборге запустили 2 автобуса.", Language: "ru"}
	a := Raw{Title: "В Выборге запустили автобусы", Decision: "accept", Reasons: []string{}, Payload: map[string]int{}, Confidence: .95, Links: [][]int{{1}}, Segments: []Segment{{"В Выборге начали курсировать 2 автобуса.", 1}}}
	checkFactReplay(t, m, a)
}

func TestChannelLeadOfflineReplay(t *testing.T) {
	t.Setenv("NEWS_MINISTRAL", "reserve")
	title := "В Выборге планируют построить школу"
	m := Material{ID: "test", URL: "https://t.me/fixture/1", Published: time.Now(), Title: title, Text: title + "\n\nПроект школы представили на обсуждение.\n\nФото: редакция", Language: "ru"}
	a := Raw{Title: "В Выборге школу планируют построить", Decision: "accept", Reasons: []string{}, Payload: map[string]int{}, Confidence: .95, Links: [][]int{{1}}, Segments: []Segment{{"Школу в Выборге планируют построить.", 1}}}
	checkFactReplay(t, m, a)
}

func checkFactReplay(t *testing.T, m Material, a Raw) {
	t.Helper()
	root := t.TempDir()
	const id = "11111111-2222-4333-8444-555555555555"
	j := recordedJournal{&journal{}, filepath.Join(root, id), id, true}
	for _, path := range []string{j.dir, filepath.Join(root, "data", "opencode-requests"), filepath.Join(root, "prompts")} {
		if err := os.MkdirAll(path, 0700); err != nil {
			t.Fatal(err)
		}
	}
	for _, name := range []string{"NEWS_RU_CLASSIFY_V12.md", "NEWS_RU_DRAFT_V18.md", "NEWS_RU_VERIFY_V18.md"} {
		data, e := os.ReadFile("../../profiles/prompts/" + name)
		if e != nil || os.WriteFile(filepath.Join(root, "prompts", name), data, 0600) != nil {
			t.Fatal(name)
		}
	}
	t.Setenv("NEWS_GO_DRAFT_INSTRUCTION", "linked-v1")
	job := Task{obj{"quality": obj{"min_relevance": 0.8}}, "profile", "obs", "sig", "r", m}
	c, err := NewOpenCode(root, "/synthetic", "http://127.0.0.1:4108", "fixture", "fixture", j)
	if err != nil {
		t.Fatal(err)
	}
	c.v3, c.facts = true, extractFacts(m)
	srv := mockV3Service(a)
	c.base = srv.URL
	w := Worker{j, j, c, time.Now}
	e := w.Prepare(context.Background(), job)
	srv.Close()
	if e != nil || j.state != "completed" {
		t.Fatal(e, j.state, j.rejection)
	}
	d, err := projectCurrent(m, a, true)
	if err != nil {
		t.Fatal(err)
	}
	commit := DraftCommit{Material: m, Draft: d, Answer: a, Route: policyRoute(m, d, false, true)}
	if commit.Route.Mode == "required" {
		commit.Review = Review{true, []string{}}
	}
	bound, _ := j.BoundMaterial(context.Background(), id, job)
	replay := func() error { return replayClaim(context.Background(), root, id, c, job, bound, commit, true) }
	c.facts = extractFacts(m)
	if err := replay(); err != nil {
		t.Fatal(err)
	}
	c.facts.rows["1"]["event"] = "закрыли"
	if replay() == nil {
		t.Fatal("altered fact accepted")
	}
}
