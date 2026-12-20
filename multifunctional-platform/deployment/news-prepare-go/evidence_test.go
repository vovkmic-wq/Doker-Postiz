package prepare

import (
	"context"
	"encoding/json"
	"reflect"
	"strings"
	"testing"
	"time"
)

func TestSelectiveTransferEvidence(t *testing.T) {
	m := Material{
		ID: "local", Title: "В Петербурге обсудили пересадочный тариф",
		URL: "https://example.org/transfer", Published: time.Now(),
		Text: "Власти обсудили новый билет. В проект включены метро и пригородные электрички. Заседание провёл председатель совета. На встрече присутствовали главы двух регионов.",
	}
	a := Raw{Title: m.Title, Decision: "accept", Confidence: .95, Reasons: []string{}, Payload: map[string]int{},
		Segments: []Segment{{"Власти обсудили билет для метро и пригородных электричек.", 1}, {"Главы двух регионов участвовали в заседании совета.", 3}},
		Links:    [][]int{{1, 2}, {3, 4}}}
	d, err := projectCurrent(m, a, true)
	if err != nil || len(d.Support) != 2 || len(d.Support[0]) != 2 || len(d.Support[1]) != 2 {
		t.Fatal("lost related evidence", err)
	}
	a.Links[1][1] = 5
	if _, err := projectCurrent(m, a, true); err == nil {
		t.Fatal("accepted nonexistent evidence")
	}
}

func TestSelectiveDraftBudget(t *testing.T) {
	m := Material{ID: "news"}
	parts := map[string]string{"1": "Первый факт.", "2": "Второй факт."}
	old := draftContext(m, parts, nil)
	current := selectiveDraftContext(m, parts, nil)
	if old["news_ru_draft_budget"].(map[string]int)["max_segments"] != 2 ||
		current["news_ru_draft_budget"].(map[string]int)["max_segments"] != 3 ||
		!strings.Contains(current["evidence_format"].(string), "[[1],[2]]") {
		t.Fatal("draft budget or evidence layout changed")
	}
}

func TestNumericEvidenceModelView(t *testing.T) {
	c := OpenCode{legacyDraft: "legacy", numericEvidence: true, prompts: map[string]string{"draft": "write"}}
	m := Material{ID: "article-uuid", URL: "https://example.org/a", Published: time.Unix(1, 0)}
	input := canon(draftContext(m, map[string]string{"1": "Первый факт.", "2": "Второй факт."}, nil))
	before := string(input)
	p, err := c.renderRequest(Writer, "draft", input)
	if err != nil || strings.Contains(p, m.ID) || !strings.Contains(p, "Второй факт.") || !strings.HasSuffix(p, numericInstruction) || before != string(input) {
		t.Fatal("numeric view", err)
	}
	c.numericEvidence = false
	old, err := c.renderRequest(Writer, "draft", input)
	if err != nil || !strings.Contains(old, m.ID) || strings.Contains(old, numericInstruction) {
		t.Fatal("v1 changed", err)
	}
}

func TestFocusCompleteLead(t *testing.T) {
	parts := map[string]string{"1": "В Петербурге прошло заседание транспортного совета. ", "2": "Совет обсудил три транспортных проекта. "}
	for _, k := range []string{"3", "4", "5", "6", "7", "8", "9", "10"} {
		parts[k] = "Дополнительный материал."
	}
	client := OpenCode{legacyDraft: "v18"}
	if !client.usesFocus(parts) || (&OpenCode{}).usesFocus(parts) {
		t.Fatal("mode")
	}
	payload, _ := json.Marshal(obj{"materials": []obj{{"text": parts}}})
	suffix := evidenceSuffix(payload)
	if !strings.Contains(suffix, "evidence_id=1") || !strings.Contains(suffix, "evidence_id=2") || strings.Contains(suffix, parts["10"]) || strings.Contains(suffix, parts["1"]) {
		t.Fatal("scope")
	}
	for _, bad := range []string{"Обсудили проекты.", "Фраза оборвалась на словах о строительстве", "«Нет оснований для изменения срока»."} {
		parts["2"] = bad
		if focusEvidence(parts) {
			t.Fatal("ambiguous lead")
		}
	}
}

func TestDraftEvidenceOrder(t *testing.T) {
	b := []byte(`{"materials":[{"text":{"1":"факт","10":"поезда","2":"совет","3":"три","4":"четыре","5":"пять","6":"шесть","7":"семь","8":"восемь","9":"девять"}}]}`)
	ordered, e := chronologicalEvidence(b)
	var a, z any
	if e != nil || json.Unmarshal(b, &a) != nil || json.Unmarshal(ordered, &z) != nil || !reflect.DeepEqual(a, z) || strings.Index(string(ordered), "совет") > strings.Index(string(ordered), "поезда") {
		t.Fatal(e)
	}
	if _, e = chronologicalEvidence([]byte(`{"materials":[{"text":{"2":"x"}}]}`)); e == nil {
		t.Fatal("gap")
	}
}
func TestTransportUnsupportedList(t *testing.T) {
	m, r := fixture(t)
	m.Text = "Совет провёл встречу в Петербурге. Участники обсудили три транспортных проекта. Среди них была КАД-2."
	r.Title = "В Петербурге обсудили транспорт"
	r.Segments = []Segment{{"В Петербурге прошло заседание совета.", 1}, {"Обсуждались КАД-2 и пригородные поезда.", 2}}
	raw, _ := json.Marshal(r)
	j := &journal{raw: raw}
	w := Worker{j, j, j, func() time.Time { return m.Published.Add(time.Minute) }}
	job := Task{map[string]any{"quality": obj{"min_relevance": 0.8}, "publication": map[string]int{"max_chars": 4000}}, "instance", "obs", "signed", "revision", m}
	if e := w.Prepare(context.Background(), job); e != nil || j.state != "review_required" || j.rejection != quoteErr.Error() || j.calls != 4 {
		t.Fatal(e, j.state, j.rejection, j.calls)
	}
}

func TestFocusedEvidenceContext(t *testing.T) {
	input := selectiveDraftContext(Material{}, nil, nil)
	hint := input["evidence_format"].(string)
	for _, want := range []string{"одно главное событие", "Не вычисляй итоги", "ровно столько групп", "[[1],[2]]", "[[4],[2],[7,8]]", "до запятой"} {
		if !strings.Contains(hint, want) {
			t.Fatal(want)
		}
	}
}

func TestFocusedEvidenceReplay(t *testing.T) {
	c := OpenCode{linked: true, v3: true, legacyDraft: "draft", numericEvidence: true}
	m := Material{ID: "archive", URL: "https://example.org/", Published: time.Unix(1, 0)}
	input := selectiveDraftContext(m, map[string]string{"1": "Example."}, nil)
	for _, hint := range []string{selectiveEvidenceFormat, previousFocusedFormat, legacySelectiveEvidenceFormat} {
		input["evidence_format"] = hint
		prompt, err := c.renderRequest(Writer, "draft", canon(input))
		if err != nil || !strings.Contains(prompt, hint) {
			t.Fatal("hint replay", err)
		}
		input["evidence_format"] = hint + "!"
		if _, err = c.renderRequest(Writer, "draft", canon(input)); err != ErrAdmission {
			t.Fatal("modified hint")
		}
	}
}
