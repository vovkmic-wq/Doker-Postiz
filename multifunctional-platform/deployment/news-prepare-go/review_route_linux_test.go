package prepare

import (
	"context"
	"fmt"
	"testing"
	"time"
)

type selectiveJournal struct{ *journal }

func (s selectiveJournal) Selective() bool { return true }

func ordinaryCases() []reviewCase {
	var result []reviewCase
	for i, noun := range []string{"выставка", "галерея", "мастерская"} {
		one := "В Петербурге открылась новая " + noun + "."
		two := "В Петербурге вход для посетителей свободный."
		first := "В Санкт-Петербурге открылась новая " + noun + "."
		second := "В Санкт-Петербурге вход для посетителей свободный."
		c := reviewCase{fmt.Sprintf("ordinary%d", i), "Культурные события", one + " " + two, first[:len(first)-1], first, second, one, two, true}
		result = append(result, c)
		bad := c
		bad.ID += "bad"
		bad.Expected = false
		bad.Second = "В Ленинградской области вход для посетителей свободный."
		result = append(result, bad)
	}
	return result
}
func routeCase(c reviewCase) (Material, Draft) {
	m := Material{"demo", c.SourceTitle, c.Source, "https://example.invalid/news/1", "ru", time.Now().UTC()}
	d := Draft{Title: c.Title, Decision: "accept", Confidence: 0.99, Body: c.First + " " + c.Second, Claims: []Claim{{c.First, c.Anchor1, m.ID}, {c.Second, c.Anchor2, m.ID}}}
	return m, d
}
func TestSelectiveRoute(t *testing.T) {
	t.Setenv("NEWS_GO_REVIEW_HOLDOUT", "1")
	t.Setenv("NEWS_GO_REVIEW_EXTRA", "1")
	for _, c := range append(reviewCases(), ordinaryCases()...) {
		m, d := routeCase(c)
		if !c.Expected && routeReview(m, d).Mode != "required" {
			t.Error("missed", c.ID)
		}
	}
	for _, c := range ordinaryCases() {
		m, d := routeCase(c)
		raw := Raw{Title: d.Title, Decision: "accept", Confidence: 0.99, Reasons: []string{}, Payload: map[string]int{}, Segments: []Segment{{c.First, 1}, {c.Second, 2}}}
		projected, err := Project(m, raw)
		if err != nil {
			t.Fatal(c.ID, err)
		}
		if (routeReview(m, projected).Mode == "skipped") != c.Expected {
			t.Fatal(c.ID, routeReview(m, projected))
		}
		j := selectiveJournal{&journal{mode: "reject", raw: canon(raw)}}
		w := Worker{j, j, j, time.Now}
		task := Task{obj{"quality": obj{"min_relevance": 0.8}}, "test", "obs", "ok", "revision", m}
		if err = w.Prepare(context.Background(), task); err != nil {
			t.Fatal(err)
		}
		if c.Expected && (j.calls != 3 || j.state != "completed") || !c.Expected && (j.calls != 4 || j.state != "review_required") {
			t.Fatal(c.ID, j.state, j.calls)
		}
	}
}

func TestReserveWorker(t *testing.T) {
	t.Setenv("NEWS_MINISTRAL", "reserve")
	for _, c := range ordinaryCases() {
		m, d := routeCase(c)
		raw := Raw{Title: d.Title, Decision: "accept", Confidence: 0.99, Reasons: []string{}, Payload: map[string]int{}, Segments: []Segment{{c.First, 1}, {c.Second, 2}}}
		j := selectiveJournal{&journal{mode: "reject", raw: canon(raw)}}
		worker := Worker{j, j, j, time.Now}
		task := Task{obj{"quality": obj{"min_relevance": 0.8}}, "test", "obs", "ok", "revision", m}
		if err := worker.Prepare(context.Background(), task); err != nil || j.calls != 3 || c.Expected && j.state != "completed" || !c.Expected && j.state != "review_required" {
			t.Fatal(c.ID, err, j.calls, j.state)
		}
	}
}
