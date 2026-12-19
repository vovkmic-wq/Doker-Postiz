package prepare

import (
	"strings"
	"testing"
)

func TestContextualEquivalence(t *testing.T) {
	t.Setenv("NEWS_GO_REVIEW_HOLDOUT", "1")
	t.Setenv("NEWS_GO_REVIEW_EXTRA", "1")
	for _, c := range reviewCases() {
		m, d := routeCase(c)
		want := c.Expected && c.ID != "station" && c.ID != "ferry"
		if (routeReview(m, d).Mode == "skipped") != want {
			t.Errorf("%s %v", c.ID, routeReview(m, d))
		}
		if !want {
			continue
		}
		for _, prefix := range []string{"не ", "до мая ", "только ", "около ", "в Москве ", "через год "} {
			for k := range d.Claims {
				_, changed := routeCase(c)
				changed.Claims[k].Text = prefix + changed.Claims[k].Text
				if routeReview(m, changed).Mode != "required" {
					t.Error("qualifier", c.ID, prefix)
				}
			}
		}
	}
	for _, pair := range [][2]string{{"Утром", "Вечером"}, {"временно", "постоянно"}, {"два", "три"}, {"районную", "частную"}, {"Васильевском", "Каменном"}, {"ремонт", "проверка"}} {
		checked := false
		for _, c := range reviewCases() {
			m, d := routeCase(c)
			for k := range d.Claims {
				if strings.Contains(d.Claims[k].Text, pair[0]) {
					checked = true
					d.Claims[k].Text = strings.ReplaceAll(d.Claims[k].Text, pair[0], pair[1])
					if routeReview(m, d).Mode == "skipped" {
						t.Error(c.ID, pair)
					}
				}
			}
		}
		if !checked {
			t.Error("missing control", pair)
		}
	}
}
