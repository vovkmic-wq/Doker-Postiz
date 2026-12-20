package prepare

import (
	"reflect"
	"testing"
	"time"
)

func TestV3GroupedReferences(t *testing.T) {
	m := Material{ID: "test", URL: "https://example.org/news", Title: "Пожарная безопасность дома", Text: "В жилых домах бывают пожары. Сигарета может стать причиной пожара. Спасатели напоминают об опасности.", Published: time.Now()}
	a := Raw{Title: m.Title, Decision: "accept", Confidence: .95, Payload: map[string]int{}, Reasons: []string{}, Segments: []Segment{{"В жилых домах бывают пожары.", 1}, {"Сигарета может стать причиной пожара.", 2}, {"Спасатели напоминают об опасности.", 3}}, Links: [][]int{{1, 2, 3}}}
	if _, err := projectCurrent(m, a, true); err == nil || err.Error() != "NEWS_RU_SENTENCE_COPIED" {
		t.Fatalf("expected copy rejection, got %v", err)
	}
	input, i := repairPlan(m, a, true)
	for _, links := range [][][]int{{{1}, {2}, {3}}, {{1, 2, 3}}} {
		b := a
		b.Links = links
		b.Segments = append([]Segment(nil), a.Segments...)
		if plan, _ := repairPlan(m, b, true); plan["failure"] != groupCopied {
			t.Fatal("three copies", links)
		}
		b.Segments[1].Text = "К пожару может привести сигарета."
		plan, _ := repairPlan(m, b, true)
		if plan["failure"] != groupCopied || len(plan["segments"].([]Segment)) != 2 {
			t.Fatal("nonadjacent copies", links)
		}
		c, ok := repairResult(m, b, []byte(`{"texts":["В жилье случаются возгорания.","Об опасности напомнили спасатели."]}`), true)
		if !ok || c.Segments[1] != b.Segments[1] || c.Segments[2].Text == b.Segments[2].Text {
			t.Fatal("wrong positions")
		}
		if _, err := projectCurrent(m, c, true); err != nil {
			t.Fatal(err)
		}
		if p, _ := repairPlan(m, c, true); p != nil {
			t.Fatal("unnecessary repair")
		}
		old, index := versionedRepairPlan(m, b, true, false)
		if index != 0 || old["failure"] != "NEWS_RU_SENTENCE_COPIED" {
			t.Fatal("legacy repair not reproduced")
		}
		for _, change := range []string{"Сигарета стала причиной пожара.", "Сигарета не может стать причиной пожара.", "В Москве произошёл пожар."} {
			wrong := c
			wrong.Segments = append([]Segment(nil), c.Segments...)
			wrong.Segments[1].Text = change
			if draft, err := projectCurrent(m, wrong, true); err == nil && policyRoute(m, draft, true, true).Mode != "required" {
				t.Fatalf("unreviewed: %s", change)
			}
		}
	}
	if i < 0 || input["failure"] != "NEWS_RU_GROUP_COPIED" {
		t.Fatal("missing bounded repair")
	}
	if _, ok := repairResult(m, a, []byte(`{"texts":["Неполный ответ."]}`), true); ok {
		t.Fatal("dropped facts")
	}
	fixed, ok := repairResult(m, a, []byte(`{"texts":["В жилье случаются возгорания.","К пожару может привести сигарета.","Об опасности напомнили спасатели."]}`), true)
	if !ok {
		t.Fatal("repair parse")
	}
	d, e := projectCurrent(m, fixed, true)
	if e != nil || len(d.Support) != 3 || d.Support[1][0].ID != 2 || d.Support[2][0].Quote != a.Segments[2].Text {
		t.Fatalf("evidence: %v", e)
	}
	if _, e := projectCurrent(m, a, false); e == nil {
		t.Fatal("legacy changed")
	}
	if !reflect.DeepEqual(a.Links, [][]int{{1, 2, 3}}) || a.Segments[0].Text != m.Text[:len(a.Segments[0].Text)] {
		t.Fatal("original changed")
	}
	fixed.Segments[1].Text = "К пожару привели 25 сигарет."
	if _, e := projectCurrent(m, fixed, true); e == nil {
		t.Fatal("invented number")
	}
	for _, bad := range [][]int{{1, 3, 2}, {1, 2}, {1, 2, 3, 4}, {1, 1, 3}} {
		a.Links = [][]int{bad}
		if _, e := projectCurrent(m, a, true); e != quoteErr {
			t.Fatalf("ambiguous %v", bad)
		}
		if _, idx := repairPlan(m, a, true); idx >= 0 {
			t.Fatal("bad links repaired")
		}
	}
}
