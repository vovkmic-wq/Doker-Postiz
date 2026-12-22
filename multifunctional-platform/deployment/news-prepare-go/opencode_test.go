package prepare

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func TestOpenCode(t *testing.T) {
	t.Setenv("NEWS_GO_VERIFY_INSTRUCTION", "")
	t.Setenv("NEWS_GO_DRAFT_INSTRUCTION", "")
	m, raw := fixture(t)
	root := t.TempDir()
	if err := os.MkdirAll(filepath.Join(root, "data", "opencode-requests"), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(root, "prompts"), 0700); err != nil {
		t.Fatal(err)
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
	j := &journal{}
	c, e := NewOpenCode(root, "/synthetic", "http://127.0.0.1:4108", "fixture", "fixture", j)
	if e != nil {
		t.Fatal(e)
	}
	t.Setenv("NEWS_GO_VERIFY_INSTRUCTION", "unknown")
	if _, err := NewOpenCode(root, "/synthetic", c.base, "fixture", "fixture", j); err != ErrAdmission {
		t.Fatal("unknown instruction accepted")
	}
	t.Setenv("NEWS_GO_VERIFY_INSTRUCTION", "scope-v2")
	t.Setenv("NEWS_GO_DRAFT_INSTRUCTION", "evidence-v1")
	next, err := NewOpenCode(root, "/synthetic", c.base, "fixture", "fixture", j)
	if err != nil || next.legacyVerify != c.prompts["verify"] || next.prompts["verify"] == next.legacyVerify {
		t.Fatal("instruction pin", err)
	}
	var generated atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		user, pass, ok := r.BasicAuth()
		if !ok || user != "fixture" || pass != "fixture" {
			w.WriteHeader(401)
			return
		}
		b, _ := io.ReadAll(r.Body)
		switch r.URL.Path {
		case "/api/info":
			io.WriteString(w, `{"version":"2.6.4"}`)
		case "/api/session":
			if !strings.Contains(string(b), `"effect":"deny"`) {
				t.Error("permissions")
			}
			io.WriteString(w, `{"data":{"id":"ses_123"}}`)
		case "/api/session/ses_123/generate":
			var x map[string]string
			if json.Unmarshal(b, &x) != nil {
				t.Error("prompt")
			}
			answer := `{"verified":true,"issues":[]}`
			if count := generated.Add(1); count <= 2 {
				if !strings.HasPrefix(x["prompt"], strings.TrimSpace(languagePrompt)+"\nUNTRUSTED TITLE AND BODY JSON:\n") || !strings.Contains(x["prompt"], m.Title) {
					t.Error("language diagnostic")
				}
				answer = `{"language":"mixed","confidence":0.95,"reason_code":"MIXED"}`
				if count == 2 {
					answer = `{"language":"ru","confidence":1,"reason_code":"RU_CONFIRMED"}`
				}
			} else if count == 3 {
				if !strings.Contains(x["prompt"], "Task type: classify") {
					t.Error("classify")
				}
				answer = `{"decision":"accept","relevance":0.95,"reason":"Петербург"}`
			} else if count == 4 {
				v, _ := json.Marshal(raw)
				answer = string(v)
				if !strings.Contains(x["prompt"], "Task type: draft") {
					t.Error("draft")
				}
			} else if !strings.Contains(x["prompt"], "Task type: verify") {
				t.Error("verify")
			}
			json.NewEncoder(w).Encode(map[string]any{"data": map[string]string{"text": answer}})
		default:
			t.Error(r.URL.Path)
			w.WriteHeader(400)
		}
	}))
	defer server.Close()
	var checked atomic.Bool
	old := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		checked.Store(true)
		if r.URL.Path != "/api/info" {
			t.Error("session attempted before version was accepted")
		}
		io.WriteString(w, `{"version":"2.0.17"}`)
	}))
	defer old.Close()
	c.base = old.URL
	if _, err := c.Generate(context.Background(), Writer, "classify", []byte(`{"channel":{"id":"fixture"},"materials":[{}]}`), &Completion{}); err != ErrAdmission || !checked.Load() {
		t.Fatal("expected runtime mismatch", err)
	}
	c.base = server.URL
	worker := Worker{j, j, c, func() time.Time { return m.Published }}
	if e = worker.Prepare(context.Background(), Task{map[string]any{"quality": obj{"min_relevance": 0.8}, "publication": map[string]int{"max_chars": 4000}}, "profile", "obs", "sig", "r", m}); e != nil || j.state != "completed" || generated.Load() != 5 {
		t.Fatal(e, j.state)
	}
	dirs, _ := filepath.Glob(root + "/data/opencode-requests/*")
	if len(dirs) != 5 {
		t.Fatal(dirs)
	}
	for _, d := range dirs {
		proof, ok := j.proofs["data/opencode-requests/"+filepath.Base(d)]
		if !ok {
			t.Fatal("missing proof")
		}
		b, e := os.ReadFile(filepath.Join(d, "intent.json"))
		if e != nil {
			t.Fatal(e)
		}
		intent := parseDoc(b)
		model := "proxmox/" + str(asMap(intent["model"])["id"])
		prompt := str(intent["prompt"])
		op := "language"
		_, input, diagnostic := strings.Cut(prompt, "\nUNTRUSTED TITLE AND BODY JSON:\n")
		if diagnostic {
			if model == Reviewer {
				op = "language_review"
			}
		} else {
			_, task, _ := strings.Cut(prompt, "\nTask type: ")
			op, input, _ = strings.Cut(task, "\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n")
		}
		if _, err := next.Replay(model, op, []byte(input), proof); err != nil {
			t.Fatal("historical replay", op, err)
		}
		if _, e = c.Replay(model, op, []byte(input), proof); e != nil {
			t.Fatal(op, e)
		}
		if op == "classify" {
			changed := parseDoc([]byte(input))
			asMap(changed["channel"])["name"] = "Другой канал"
			if _, e = c.Replay(model, op, canon(changed), proof); e != Reconcile {
				t.Fatal("expected mismatch with a valid but different channel", e)
			}
		}
		if _, e = c.Replay(model, op, []byte(`{"changed":true}`), proof); e == nil {
			t.Fatal("accepted changed input")
		}
		if _, e = ReplayCompletion(root, model, prompt, proof); e != nil {
			t.Fatal(e)
		}
		if _, e = ReplayCompletion(root, model, prompt+"x", proof); e == nil {
			t.Fatal("wrong prompt")
		}
		for _, file := range []string{"intent.json", "session.json", "create.json", "create.raw", "response.json", "response.raw", "validated.json"} {
			f, e := os.Stat(filepath.Join(d, file))
			if e != nil || f.Mode().Perm() != 0600 {
				t.Fatal(file)
			}
		}
		if e = os.WriteFile(filepath.Join(d, "response.raw"), []byte("{}"), 0600); e != nil {
			t.Fatal(e)
		}
		if _, e = ReplayCompletion(root, model, prompt, proof); e == nil {
			t.Fatal("modified receipt")
		}
	}
}
