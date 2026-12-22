package prepare

import (
	"bytes"
	"testing"
	"time"
)

func TestNumericReferenceConfirmation(t *testing.T) {
	const proof = "В Петербурге закончили ремонт 2 км дорог и 100 метров тротуаров."
	m := Material{ID: "test", URL: "https://example.org/", Published: time.Now(), Text: "В городе открыли парк. " + proof}
	a := Raw{Title: "Ремонт дорог", Decision: "accept", Reasons: []string{}, Payload: map[string]int{}, Confidence: .95, Links: [][]int{{1}}, Segments: []Segment{{"В Санкт-Петербурге завершили ремонт 2000 метров дорог и 100 м тротуаров.", 1}}}
	before := canon(a)
	p, _ := repairPlan(m, a, true)
	if p["failure"] != linkConflict || p["previous_sha256"] != sha(before) {
		t.Fatal("numeric link not proposed")
	}
	c := OpenCode{numericEvidence: true, linked: true, v3: true}
	if prompt, err := c.renderRequest(Writer, "repair", canon(p)); err != nil || prompt == "" {
		t.Fatal("missing link request", err)
	}
	c.facts = &factSet{source: m, rows: map[string]obj{"1": {"event": "открыли"}}}
	if prompt, err := c.renderRequest(Writer, "repair", canon(p)); err != ErrAdmission || prompt != "" {
		t.Fatal("facts-only writer received original fragments")
	}
	fixed, ok := repairResult(m, a, []byte(`{"evidence_ids":[[2]]}`), true)
	if !ok || fixed.Segments[0].EvidenceID != 2 || fixed.Segments[0].Text != a.Segments[0].Text || !bytes.Equal(before, canon(a)) {
		t.Fatal("confirmation")
	}
	for _, bad := range []string{`{"evidence_ids":[[1]]}`, `{"evidence_ids":[[2,1]]}`, `{"text":"замена"}`} {
		if _, ok := repairResult(m, a, []byte(bad), true); ok {
			t.Fatal(bad)
		}
	}
	if p, _ := repairPlan(m, a, false); p["failure"] == linkConflict {
		t.Fatal("legacy")
	}
	for _, other := range []string{proof + " " + proof, "В Ленобласти закончили ремонт 2 км дорог и 100 метров тротуаров.", "В Петербурге не закончили ремонт 2 км дорог и 100 метров тротуаров.", "В Петербурге закончили ремонт 100 метров дорог и 2 км тротуаров."} {
		m.Text = "В городе открыли парк. " + other
		if p, _ := repairPlan(m, a, true); p["failure"] == linkConflict {
			t.Fatal(other)
		}
	}
}
