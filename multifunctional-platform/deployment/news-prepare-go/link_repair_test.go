package prepare

import (
	"strings"
	"testing"
	"time"
)

func TestOneFragmentRepair(t *testing.T) {
	m := Material{ID: "test", URL: "https://example.org/", Published: time.Now(), Text: "В Петербурге запланировано более 300 мероприятий во всех 18 районах города."}
	a := Raw{Title: "Праздники в Петербурге", Decision: "accept", Reasons: []string{}, Payload: map[string]int{}, Confidence: .95, Links: [][]int{{1}}, Segments: []Segment{{"Петербург планирует более 300 мероприятий.", 1}, {"Они охватят все 18 районов города.", 1}}}
	plan, idx := repairPlan(m, a, true)
	if idx != 1 || plan["failure"] != linkConflict {
		t.Fatal(idx)
	}
	c := OpenCode{numericEvidence: true, linked: true, v3: true}
	prompt, err := c.renderRequest(Writer, "repair", canon(plan))
	if err != nil || !strings.Contains(prompt, `{"evidence_ids":[[1],[1]]}`) {
		t.Fatal("single fragment instruction missing", err)
	}
	old := c
	old.legacyLinkReplay = true
	prior, err := old.renderRequest(Writer, "repair", canon(plan))
	if err != nil || prior != strings.TrimSpace(linkRepairPrompt)+"\nUNTRUSTED MATERIALS:\n"+string(canon(plan)) {
		t.Fatal("historical request changed", err)
	}
	if _, err := c.Replay(Writer, "repair", canon(plan), Completion{Prompt: "unknown"}); err != Reconcile {
		t.Fatal("unrecognized historical prompt", err)
	}
	if singleLinkInput(canon(obj{"failure": linkConflict, "fragments": obj{"1": "a", "2": "b"}})) {
		t.Fatal("multi-fragment request routed as single")
	}
	for _, invalid := range []string{`{"evidence_ids":[[1],[1,2]]}`, `{"evidence_ids":[[1],[]]}`} {
		if _, ok := repairResult(m, a, []byte(invalid), true); ok {
			t.Fatal("accepted unsupported evidence", invalid)
		}
	}
	if _, ok := repairResult(m, a, []byte(`{"evidence_ids":[[1],[1]]}`), true); !ok {
		t.Fatal("valid references rejected")
	}
}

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

func TestMissingEvidenceRow(t *testing.T) {
	m := Material{ID: "test", URL: "https://example.org/", Published: time.Now(), Text: "В городе начался ремонт. Утром заменили трубу. Вечером возобновили движение. Заменили покрытие. Восстановили освещение. Открыли переход."}
	a := Raw{Title: "Ремонт в городе", Decision: "accept", Reasons: []string{}, Payload: map[string]int{}, Confidence: .95, Links: [][]int{{1, 2, 3}, {4, 5, 6}}, Segments: []Segment{{"В городе приступили к ремонту.", 1}, {"Трубу заменили утром.", 2}, {"Вечером возобновили движение.", 3}}}
	before := sha(canon(a))
	plan, i := repairPlan(m, a, true)
	if plan["failure"] != linkConflict || i != 2 {
		t.Fatal("missing row not routed", i)
	}
	if _, i := repairPlan(m, a, false); i >= 0 {
		t.Fatal("legacy")
	}
	for _, bad := range []string{`{"evidence_ids":[[1],[2],[3]]}`, `{"evidence_ids":[[1,2,3],[2],[]]}`, `{"evidence_ids":[[1,2,3],[2],[99]]}`, `{"evidence_ids":[[1,2,3],[2],[4]]}`} {
		if _, ok := repairResult(m, a, []byte(bad), true); ok {
			t.Fatal(bad)
		}
	}
	b, ok := repairResult(m, a, []byte(`{"evidence_ids":[[1,2,3],[2],[3]]}`), true)
	if !ok || sha(canon(a)) != before {
		t.Fatal("lost original")
	}
	if _, err := projectCurrent(m, b, true); err == nil {
		t.Fatal("copied sentence accepted")
	}
}
