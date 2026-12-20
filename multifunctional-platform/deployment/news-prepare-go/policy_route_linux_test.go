package prepare

import (
	"testing"
	"time"
)

func TestV3Projection(t *testing.T) {
	m := Material{ID: "test", URL: "https://example.org/news", Published: time.Now(), Title: "В Петербурге ожидается до +5 градусов", Text: "В городе пройдут дожди. Ветер усилится вечером. Ночью осадки прекратятся."}
	a := Raw{Title: m.Title, Decision: "accept", Confidence: .95, Reasons: []string{}, Payload: map[string]int{}, Links: [][]int{{1}, {2}, {3}}, Segments: []Segment{{"В городе ожидаются дожди.", 1}, {"Вечером усилится ветер.", 2}, {"Осадки прекратятся ночью.", 3}}}
	if _, e := Project(m, a); e == nil {
		t.Fatal("legacy projection changed")
	}
	d, e := projectCurrent(m, a, true)
	if e != nil || len(d.Claims) != 3 {
		t.Fatal(e)
	}
	if !matchesPolicyRoute(m, d, policyRoute(m, d, false, true)) {
		t.Fatal("route")
	}
	a.Title = "В Петербурге ожидается до −5 градусов"
	if _, e = projectCurrent(m, a, true); e != quoteErr {
		t.Fatal("altered headline", e)
	}
	for _, s := range []string{"до -5 градусов", "до −5 градусов", "до минус 5 градусов"} {
		if signedValuesMatch(s, "до +5 градусов") || signedValuesMatch("до 5 градусов", s) {
			t.Fatal(s)
		}
	}
	if !signedValuesMatch("до −5 градусов", "до минус 5 градусов") {
		t.Fatal("negative aliases")
	}
}
