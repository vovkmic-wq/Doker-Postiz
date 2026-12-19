package prepare

import (
	"testing"
	"time"
)

func TestModeEvidence(t *testing.T) {
	if modeEvidence("Службы работают в штатном режиме.", "Службы работают в аварийном режиме.") != quoteErr {
		t.Fatal("режим подменён")
	}
	if modeEvidence("Службы по сути работают в усиленном режиме.", "Службы фактически работают в усиленном режиме.") != nil {
		t.Fatal("равнозначная оговорка")
	}
	m := Material{Published: time.Unix(1, 0), ID: "test", URL: "https://example.org/", Text: "Уважаемые работники и ветераны органов безопасности Российской Федерации! Поздравляю вас с профессиональным праздником. Для Ленинградской области этот день имеет особый смысл. Мы живём в приграничном регионе, который сегодня фактически работает в прифронтовом режиме."}
	line := "В Ленинградской области работники и ветераны органов безопасности отмечают профессиональный праздник в условиях приграничного региона, работающего в прифронтовом режиме."
	a := Raw{Title: "Праздник в Ленинградской области", Decision: "accept", Reasons: []string{}, Payload: map[string]int{}, Confidence: .95, Links: [][]int{{1, 2, 3}}, Segments: []Segment{{line, 1}}}
	if _, err := Project(m, a); err != nil {
		t.Fatal("historical projection", err)
	}
	for _, tc := range []struct {
		ids          []int
		text, reason string
	}{
		{[]int{1, 2, 3}, line, quoteErr.Error()},
		{[]int{2, 3, 4}, line, "NEWS_RU_QUALIFIER_CHANGED"},
		{[]int{3, 4}, "Этот день особенно важен для Ленинградской области, которая сейчас фактически работает в прифронтовом режиме.", ""},
		{[]int{3, 4}, "Для приграничной Ленинградской области этот день особенно важен.", ""},
	} {
		a.Links[0], a.Segments[0] = tc.ids, Segment{tc.text, tc.ids[0]}
		input, idx := repairInput(m, a)
		if tc.reason == "" {
			if idx != -1 {
				t.Error("unexpected repair", input)
			}
		} else if idx != 0 || input["failure"] != tc.reason {
			t.Error(tc.ids, idx, input["failure"])
		}
	}
}
