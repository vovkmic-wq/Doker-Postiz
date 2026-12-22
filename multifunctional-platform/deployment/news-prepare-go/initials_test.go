package prepare

import (
	"strings"
	"testing"
	"time"
)

func TestInitialEvidenceBoundary(t *testing.T) {
	m := Material{ID: "example", URL: "https://example.org/", Published: time.Unix(1797710000, 0), Text: "Сегодня, 19 декабря, в центре имени А. В. Суворова состоялся финал гонок. За победу боролись 50 пилотов. Выступили более 200 студентов."}
	parts, err := numberedSource(m.Text, false)
	if err != nil || len(parts) != 5 || parts["2"] != "В. " {
		t.Fatal("historical numbering")
	}
	a := Raw{Title: "В центре прошёл финал гонок", Decision: "accept", Segments: []Segment{{"Финал гонок состоялся в центре имени А. В. Суворова 19 декабря.", 3}}, Links: [][]int{{3, 4, 5}}, Confidence: .95, Reasons: []string{}, Payload: map[string]int{}}
	if _, err := Project(m, a); err != quoteErr {
		t.Fatal("unlinked date", err)
	}
	a.Links = [][]int{{3, 1, 2}}
	if _, err := Project(m, a); err != nil {
		t.Fatal(err)
	}
	a.Segments[0].Text = strings.Replace(a.Segments[0].Text, "19 декабря", "19 ноября", 1)
	if _, err := Project(m, a); err != quoteErr {
		t.Fatal("month substitution", err)
	}
}
