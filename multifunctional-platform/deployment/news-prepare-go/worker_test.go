package prepare

import (
	"context"
	_ "embed"
	"encoding/json"
	"errors"
	"os"
	"reflect"
	"strings"
	"testing"
	"time"
)

//go:embed python-v17.json
var v17fixture []byte

func fixture(t *testing.T) (Material, Raw) {
	b := v17fixture
	var v struct {
		Source Material
		Raw    Raw
		Draft  Draft
		Verify map[string]any
		Parts  map[string]map[string]string
	}
	if err := json.Unmarshal(b, &v); err != nil {
		t.Fatal(err)
	}
	v.Source.Published = time.Unix(1796144744, 0)
	d, e := Project(v.Source, v.Raw)
	if e != nil || !reflect.DeepEqual(d, v.Draft) {
		t.Fatalf("projection mismatch: %v %+v", e, d)
	}
	verify, _ := json.Marshal(previousReviewContext(v.Source, d))
	expected, _ := json.Marshal(v.Verify)
	if string(verify) != string(expected) {
		t.Fatal("review mismatch", string(verify), string(expected))
	}
	for x, want := range v.Parts {
		got, e := Numbered(x)
		if e != nil || !reflect.DeepEqual(got, want) {
			t.Fatal("fragment mismatch", e)
		}
	}
	return v.Source, v.Raw
}

func TestParity(t *testing.T) {
	m, r := fixture(t)
	r.Segments[1].Text = strings.Replace(r.Segments[1].Text, "8,07%", "8%", 1)
	if _, e := Project(m, r); e != quoteErr {
		t.Fatal(e)
	}
	m.Text = "Не все компании готовы вести чаты. " + m.Text
	r.Segments[0].Text = "Управляющие компании не готовы отвечать на вопросы."
	if _, e := Project(m, r); e == nil || e.Error() != "NEWS_RU_QUALIFIER_CHANGED" {
		t.Fatal(e)
	}
}
func TestPrompts(t *testing.T) {
	for _, task := range []string{"draft", "verify"} {
		b, e := os.ReadFile("../../profiles/prompts/NEWS_RU_" + strings.ToUpper(task) + "_V18.md")
		old, err := os.ReadFile("../../profiles/prompts/NEWS_RU_" + strings.ToUpper(task) + "_V17.md")
		if err != nil || validateVersionedInstruction(previousVersion, task, string(old)) != nil || ValidateInstruction(task, string(old)) == nil || validateVersionedInstruction(previousVersion, task, string(b)) == nil {
			t.Fatal("version mismatch", task)
		}
		if e != nil || ValidateInstruction(task, string(b)) != nil || ValidateInstruction(task, string(b)+"x") == nil {
			t.Fatal(task)
		}
	}
}

type journal struct {
	rejection     string
	raw           []byte
	claimed, lost bool
	state, mode   string
	calls         int
	history       []string
	proofs        map[string]Completion
}

func (j *journal) BoundMaterial(_ context.Context, _ string, t Task) (obj, error) {
	m := t.Source
	return obj{"id": m.ID, "title": m.Title, "text": m.Text, "url": m.URL}, nil
}
func (j *journal) Check(context.Context) error {
	if j.lost {
		return Lost
	}
	return nil
}
func (j *journal) Claim(_ context.Context, t Task) (string, error) {
	if j.claimed {
		return "", errors.New("duplicate")
	}
	j.claimed = true
	return "1", nil
}
func (j *journal) Attempt(_ context.Context, id, op string, _ [32]byte) error {
	j.history = append(j.history, "intent "+op)
	return nil
}
func (j *journal) Receipt(_ context.Context, id, op string, _ []byte, p Completion) error {
	if j.proofs == nil {
		j.proofs = map[string]Completion{}
	}
	j.proofs[p.Directory] = p
	j.history = append(j.history, "receipt "+op)
	return nil
}
func (j *journal) RejectDraft(_ context.Context, id, code string) error {
	j.state, j.rejection = "review_required", code
	return nil
}
func (j *journal) Finish(_ context.Context, id, state string, _ *Draft) error {
	j.state = state
	return nil
}
func (j *journal) Generate(_ context.Context, model, op string, _ []byte, _ *Completion) ([]byte, error) {
	j.calls++
	if j.history[len(j.history)-1] != "intent "+op {
		panic("uncommitted attempt")
	}
	if j.mode == "lost" {
		j.lost = true
	}
	if j.mode == "timeout" {
		return nil, context.DeadlineExceeded
	}
	if op == "language" && model == Writer {
		return []byte(`{"language":"mixed","confidence":0.95,"reason_code":"MIXED"}`), nil
	}
	if op == "language_review" && model == Reviewer {
		return []byte(`{"language":"ru","confidence":1.0,"reason_code":"RU_CONFIRMED"}`), nil
	}
	if op == "draft" && model == Writer {
		return j.raw, nil
	}
	if op == "classify" && model == Writer {
		if j.mode == "scope" {
			return []byte(`{"relevance":0.2,"decision":"accept","reason":"далеко"}`), nil
		}
		return []byte(`{"relevance":0.9,"decision":"accept","reason":"регион"}`), nil
	}
	if model != Reviewer || op != "verify" {
		panic("unexpected model")
	}
	if j.mode == "reject" {
		return []byte(`{"verified":false,"issues":["не все"]}`), nil
	}
	return []byte(`{"verified":true,"issues":[]}`), nil
}
func TestWriterRejectIsNotParseError(t *testing.T) {
	m, answer := fixture(t)
	answer.Decision = "reject"
	for _, tc := range []struct {
		reason string
		want   string
	}{
		{"Недостаточная достоверность источника", "NEWS_RU_WRITER_REJECTED"},
		{"geography_mismatch", "NEWS_RU_WRITER_GEOGRAPHY_MISMATCH"},
		{"недостаточная_связь_с_географией", "NEWS_RU_WRITER_GEOGRAPHY_MISMATCH"},
		{"неподтверждённая_география_и_дата", "NEWS_RU_WRITER_REJECTED"},
		{"   ", "NEWS_RU_DRAFT_RAW_INVALID"},
	} {
		response := answer
		if tc.reason == "geography_mismatch" {
			response.Links = [][]int{{1}}
			response.Segments = response.Segments[:1]
			response.Confidence = 0.95
		}
		response.Reasons = []string{tc.reason}
		raw, _ := json.Marshal(response)
		j := &journal{raw: raw}
		w := Worker{j, j, j, func() time.Time { return m.Published.Add(time.Minute) }}
		task := Task{obj{"quality": obj{"min_relevance": 0.8}}, "instance", "obs", "signed", "revision", m}
		err := w.Prepare(context.Background(), task)
		if err != nil || j.state != "review_required" || j.rejection != tc.want || j.calls != 4 {
			t.Fatal(err, j.rejection, j.state, j.calls)
		}
		if w.Prepare(context.Background(), task) == nil || j.calls != 4 {
			t.Fatal("retried writer rejection")
		}
	}
}
func TestFencing(t *testing.T) {
	m, r := fixture(t)
	m.Language = "und"
	raw, _ := json.Marshal(r)
	for _, mode := range []string{"ok", "lost", "timeout", "reject", "stale", "scope"} {
		j := &journal{mode: mode, raw: raw}
		now := m.Published.Add(time.Minute)
		if mode == "stale" {
			now = m.Published.Add(2 * time.Hour)
		}
		w := Worker{j, j, j, func() time.Time { return now }}
		job := Task{map[string]any{"quality": obj{"min_relevance": 0.8}, "publication": map[string]int{"max_chars": 4000}}, "instance", "obs", "signed", "revision", m}
		err := w.Prepare(context.Background(), job)
		switch mode {
		case "ok":
			if err != nil || j.state != "completed" || j.calls != 5 {
				t.Fatal(mode, err)
			}
		case "scope":
			if err != nil || j.state != "review_required" || j.calls != 3 {
				t.Fatal(mode)
			}
		case "reject":
			if err != nil || j.state != "review_required" {
				t.Fatal(mode)
			}
		case "stale":
			if j.claimed || err == nil {
				t.Fatal(mode)
			}
		default:
			if err == nil || j.calls != 1 || j.state != "" {
				t.Fatal(mode)
			}
		}
		count := j.calls
		j.lost = false
		if w.Prepare(context.Background(), job) == nil || j.calls != count {
			t.Fatal("retry", mode)
		}
	}
}
