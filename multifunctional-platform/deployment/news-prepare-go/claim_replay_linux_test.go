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
func TestRestartReplay(t *testing.T) {
	for _, mode := range []string{"all", "required", "skipped"} {
		t.Run(mode, func(t *testing.T) {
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
			if mode == "skipped" {
				r := ordinaryCases()[0]
				m, _ = routeCase(r)
				raw = Raw{Title: r.Title, Decision: "accept", Confidence: 0.99, Reasons: []string{}, Payload: map[string]int{}, Segments: []Segment{{r.First, 1}, {r.Second, 2}}}
			}
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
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
					case strings.Contains(p["prompt"], "Task type: classify"):
						v = `{"decision":"accept","relevance":0.95,"reason":"Петербург"}`
					case strings.Contains(p["prompt"], "Task type: draft"):
						v = string(canon(raw))
					case strings.Contains(p["prompt"], "Task type: verify"):
						v = `{"verified":true,"issues":[]}`
					}
					json.NewEncoder(w).Encode(obj{"data": obj{"text": v}})
				default:
					w.WriteHeader(404)
				}
			}))
			c.base = srv.URL
			job := Task{obj{"quality": obj{"min_relevance": 0.8}}, "profile", "obs", "sig", "r", m}
			worker := Worker{j, j, c, func() time.Time { return m.Published }}
			err := worker.Prepare(context.Background(), job)
			srv.Close()
			if err != nil || j.state != "completed" {
				t.Fatal(err, j.state)
			}
			draft, err := Project(m, raw)
			if err != nil {
				t.Fatal(err)
			}
			d := DraftCommit{Material: m, Draft: draft, Answer: raw, Review: Review{true, []string{}}}
			if j.selective {
				d.Route = routeReview(m, draft)
			}
			if mode == "skipped" {
				d.Review = Review{}
			}
			offline, e := NewOpenCode(root, "/synthetic", "http://127.0.0.1:4108", "fixture", "fixture", &journal{})
			if e != nil {
				t.Fatal(e)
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
			if mode == "skipped" {
				d.Review = Review{true, []string{}}
				if check() == nil {
					t.Fatal("fabricated verification")
				}
				d.Review = Review{}
			}
			if mode == "skipped" {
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
