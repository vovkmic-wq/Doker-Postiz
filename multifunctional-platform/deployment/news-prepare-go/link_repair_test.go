package prepare

import (
	"testing"
	"time"
)

func TestSelectiveLinkRepair(t *testing.T) {
	m := Material{ID: "test", URL: "https://example.org/", Published: time.Now(), Text: "В Петербурге открыли новую станцию метро. На станции работают четыре эскалатора. На платформе установили новые указатели."}
	a := Raw{Title: "В Петербурге открыта станция метро", Decision: "accept", Reasons: []string{}, Payload: map[string]int{}, Confidence: .95, Links: [][]int{{1}, {3}}, Segments: []Segment{{"В Петербурге открылась новая станция метро.", 1}, {"Станцию оборудовали четырьмя эскалаторами.", 2}}}
	before := sha(canon(a))
	plan, idx := repairPlan(m, a, true)
	if idx < 0 || plan["failure"] != "NEWS_RU_LINK_CONFLICT" {
		t.Fatal("missing link repair", idx)
	}
	if _, idx := repairPlan(m, a, false); idx >= 0 {
		t.Fatal("legacy behavior changed")
	}
	for _, body := range []string{`{"evidence_ids":[[1],[99]]}`, `{"evidence_ids":[[1],[2,2]]}`, `{"evidence_ids":[[1]]}`, `{"evidence_ids":[[1],[2]],"title":"new"}`, `{"evidence_ids":[[2],[2]]}`} {
		if _, ok := repairResult(m, a, []byte(body), true); ok {
			t.Fatal(body)
		}
	}
	b, ok := repairResult(m, a, []byte(`{"evidence_ids":[[1],[2]]}`), true)
	if !ok || b.Links[1][0] != 2 || b.Segments[1] != a.Segments[1] || sha(canon(a)) != before {
		t.Fatal("changed original or lost text")
	}
	if _, err := projectCurrent(m, b, true); err != nil {
		t.Fatal(err)
	}
}
