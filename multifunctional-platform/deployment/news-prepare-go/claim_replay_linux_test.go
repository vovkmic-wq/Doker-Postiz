package prepare

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

type recordedJournal struct {
	*journal
	dir, id   string
	selective bool
}

func (j recordedJournal) Selective() bool { return j.selective }
func (j recordedJournal) Attempt(ctx context.Context, id, op string, sum [32]byte) error {
	return record(j.dir, op+".intent.json", obj{"claim_id": j.id, "operation": op, "input_sha256": fmt.Sprintf("%x", sum)})
}
func (j recordedJournal) Receipt(ctx context.Context, id, op string, raw []byte, c Completion) error {
	data, e := os.ReadFile(filepath.Join(j.dir, op+".intent.json"))
	if e != nil {
		return e
	}
	v := parseDoc(data)
	v["native_completion"] = c
	return record(j.dir, op+".receipt.json", v)
}

const forecast = "Синоптики прогнозируют дожди в Санкт-Петербурге."

func TestRestartReplay(t *testing.T) {
	for _, mode := range []string{"all", "required", "skipped", "v3-title", "v3-repaired", "v3-group", "v3-denied", "v3-realigned-manual"} {
		t.Run(mode, func(t *testing.T) {
			realigned := mode == "v3-realigned-manual"
			if realigned {
				t.Setenv("NEWS_MINISTRAL", "reserve")
			}
			root := t.TempDir()
			const id = "11111111-2222-4333-8444-555555555555"
			dir := filepath.Join(root, id)
			for _, p := range []string{dir, filepath.Join(root, "data", "opencode-requests"), filepath.Join(root, "prompts")} {
				if err := os.MkdirAll(p, 0700); err != nil {
					t.Fatal(err)
				}
			}
			for _, name := range []string{"NEWS_RU_CLASSIFY_V12.md", "NEWS_RU_DRAFT_V18.md", "NEWS_RU_VERIFY_V18.md"} {
				b, e := os.ReadFile("../../profiles/prompts/" + name)
				if e != nil {
					t.Fatal(e)
				}
				if e = os.WriteFile(filepath.Join(root, "prompts", name), b, 0600); e != nil {
					t.Fatal(e)
				}
			}
			j := recordedJournal{&journal{}, dir, id, mode != "all"}
			c, e := NewOpenCode(root, "/synthetic", "http://127.0.0.1:4108", "fixture", "fixture", j)
			if e != nil {
				t.Fatal(e)
			}
			m, raw := fixture(t)
			v3 := strings.HasPrefix(mode, "v3-")
			if v3 {
				c.v3, c.numericEvidence, c.linked = true, true, true
				m.Title, m.Text = "Разгар зимы — в Петербурге потеплеет до +5 градусов", "Синоптики обещают дожди."
				raw = Raw{Title: m.Title, Decision: "accept", Confidence: .95, Reasons: []string{}, Payload: map[string]int{}, Segments: []Segment{{forecast, 1}}, Links: [][]int{{1}}}
				if mode == "v3-repaired" {
					raw.Title = "В Петербурге ожидается до +6 градусов"
				}
			}
			if mode == "skipped" {
				r := ordinaryCases()[0]
				m, _ = routeCase(r)
				raw = Raw{Title: r.Title, Decision: "accept", Confidence: 0.99, Reasons: []string{}, Payload: map[string]int{}, Segments: []Segment{{r.First, 1}, {r.Second, 2}}}
			}
			group := mode == "v3-group" || mode == "v3-denied" || realigned
			if group {
				m.Title = "Пожарная безопасность дома"
				m.Text = "В жилых домах бывают пожары. Сигарета может стать причиной пожара. Спасатели напоминают об опасности."
				raw.Title = m.Title
				raw.Links = [][]int{{1}, {2}, {3}}
				raw.Segments = []Segment{{"В жилых домах бывают пожары.", 1}, {"К пожару может привести сигарета.", 2}, {"Спасатели напоминают об опасности.", 3}}
			}
			if realigned {
				raw.Segments[2].EvidenceID = 2
				raw.Links[2] = []int{2}
			}
			srv := mockV3Review(raw, mode == "v3-denied")
			c.base = srv.URL
			job := Task{obj{"quality": obj{"min_relevance": 0.8}}, "profile", "obs", "sig", "r", m}
			worker := Worker{j, j, c, func() time.Time { return m.Published }}
			err := worker.Prepare(context.Background(), job)
			srv.Close()
			if mode == "v3-denied" {
				if err != nil || j.state != "review_required" {
					t.Fatal(err, j.state)
				}
				return
			}
			if group {
				raw.Segments[0].Text = "В жилье случаются возгорания."
				raw.Segments[2].Text = "Об опасности напомнили спасатели."
			}
			expected := "completed"
			if realigned {
				expected = "review_required"
				raw.Segments[2].EvidenceID = 3
				raw.Links[2] = []int{3}
			}
			if err != nil || j.state != expected {
				t.Fatal(err, j.state)
			}
			if mode == "v3-repaired" {
				raw.Title = forecast
			}
			draft, err := replayProjection(m, raw, v3)
			if err != nil {
				t.Fatal(err)
			}
			d := DraftCommit{Material: m, Draft: draft, Answer: raw, Review: Review{true, []string{}}}
			if j.selective {
				d.Route = policyRoute(m, draft, mode == "v3-repaired" || group, v3)
				if group && d.Route.Mode != "required" {
					t.Fatal(d.Route)
				}
			}
			if mode == "skipped" || v3 && !group {
				if d.Route.Mode != "skipped" {
					t.Fatal(d.Route)
				}
				d.Review = Review{}
			}
			if realigned {
				d.Route.Mode = "manual"
				d.Review = Review{}
				d.Checks = []string{"EDITOR_REVIEW_REQUIRED"}
			}
			offline, e := NewOpenCode(root, "/synthetic", "http://127.0.0.1:4108", "fixture", "fixture", &journal{})
			if e != nil {
				t.Fatal(e)
			}
			if v3 {
				offline.v3, offline.numericEvidence, offline.linked = true, true, true
			}
			material, _ := j.BoundMaterial(context.Background(), id, job)
			check := func() error {
				return replayClaim(context.Background(), root, id, offline, job, material, d, j.selective)
			}
			if err = check(); err != nil {
				t.Fatal("offline", err)
			}
			d.Draft.Title += "!"
			if check() == nil {
				t.Fatal("changed headline accepted")
			}
			d.Draft = draft
			if realigned {
				if err = os.Remove(filepath.Join(dir, "repair.receipt.json")); err != nil {
					t.Fatal(err)
				}
				if check() == nil {
					t.Fatal("repair without receipt accepted")
				}
				return
			}
			if mode == "skipped" || v3 && !group {
				d.Review = Review{true, []string{}}
				if check() == nil {
					t.Fatal("fabricated verification")
				}
				d.Review = Review{}
			}
			if mode == "skipped" || v3 && !group {
				if err = record(dir, "verify.intent.json", obj{"unexpected": true}); err != nil {
					t.Fatal(err)
				}
			} else {
				if err = os.Remove(filepath.Join(dir, "verify.receipt.json")); err != nil {
					t.Fatal(err)
				}
			}
			if check() == nil {
				t.Fatal("altered claim accepted")
			}
		})
	}
}

func mockV3Service(raw Raw) *httptest.Server {
	return mockV3Review(raw, false)
}

func mockV3Review(raw Raw, deny bool) *httptest.Server {
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/info":
			io.WriteString(w, `{"version":"2.6.4"}`)
		case "/api/session":
			io.WriteString(w, `{"data":{"id":"ses_123"}}`)
		case "/api/session/ses_123/generate":
			var p map[string]string
			json.NewDecoder(r.Body).Decode(&p)
			v := `{"language":"ru","confidence":1,"reason_code":"RU_CONFIRMED"}`
			switch {
			case strings.HasPrefix(p["prompt"], strings.TrimSpace(groupedRepairPrompt)):
				v = string(canon(obj{"texts": []string{"В жилье случаются возгорания.", "Об опасности напомнили спасатели."}}))
			case strings.Contains(p["prompt"], "Исправь только заголовок"):
				v = string(canon(obj{"text": forecast}))
			case strings.Contains(p["prompt"], "Task type: classify"):
				v = `{"decision":"accept","relevance":0.95,"reason":"Петербург"}`
			case strings.Contains(p["prompt"], "Task type: draft"):
				v = string(canon(raw))
			case strings.Contains(p["prompt"], "Task type: verify"):
				v = `{"verified":true,"issues":[]}`
				if deny {
					v = `{"verified":false,"issues":["FACT"]}`
				}
			}
			json.NewEncoder(w).Encode(obj{"data": obj{"text": v}})
		default:
			w.WriteHeader(404)
		}
	}))
}
