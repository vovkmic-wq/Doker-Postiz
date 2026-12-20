package prepare

import (
	"strings"
	"testing"
	"time"
)

func TestTitleOnlyRepair(t *testing.T) {
	m := Material{ID: "test", URL: "https://example.org/", Published: time.Now(), Text: "В Петербурге ночью 20 декабря загорелись бытовки на стройплощадке в Василеостровском районе, сообщили в пресс-службе городского ГУ МЧС. Огонь занялся на территории ЖК \"Новая Земля\". Сообщение о пожаре поступило спасателям в 00:03 мск 20 декабря, горели бытовки на проспекте Крузенштерна."}
	a := Raw{Title: "В Василеостровском районе горели 11 бытовок", Decision: "accept", Reasons: []string{}, Payload: map[string]int{}, Confidence: .95, Links: [][]int{{1, 2, 3}}, Segments: []Segment{{"В Василеостровском районе Петербурга ночью 20 декабря загорелись бытовки на стройплощадке ЖК «Новая Земля».", 1}}}
	if _, err := projectNew(m, a); err != quoteErr {
		t.Fatal(err)
	}
	input, idx := repairInput(m, a)
	if idx != len(a.Segments) || input["failure"] != "NEWS_RU_TITLE_NUMBER_MISSING_IN_BODY" {
		t.Fatal(idx, input)
	}
	c := &OpenCode{linked: true, numericEvidence: true}
	if prompt, err := c.renderRequest(Writer, "repair", canon(input)); err != nil || !strings.Contains(prompt, "только заголовок") {
		t.Fatal(err)
	}
	b, ok := applyRepair(m, a, []byte(`{"text":"На стройплощадке Петербурга загорелись бытовки"}`))
	if !ok || b.Title == a.Title || b.Segments[0] != a.Segments[0] {
		t.Fatal(b)
	}
	d, err := projectNew(m, b)
	if err != nil || len(d.Support[0]) != 3 || checkedRoute(m, d, true).Mode == "skipped" {
		t.Fatal(err)
	}
	bad, ok := applyRepair(m, a, []byte(`{"text":"В Петербурге сгорели 12 бытовок"}`))
	if _, err := projectNew(m, bad); ok && err == nil {
		t.Fatal("unsupported number")
	}
}
