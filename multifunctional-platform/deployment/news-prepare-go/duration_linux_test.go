package prepare

import "testing"

func TestDurationConflict(t *testing.T) {
	t.Setenv("NEWS_GO_REVIEW_HOLDOUT", "1")
	t.Setenv("NEWS_GO_REVIEW_EXTRA", "1")
	n := 0
	for _, c := range append(ordinaryCases(), reviewCases()...) {
		_, d := routeCase(c)
		if durationConflict(d) != (c.ID == "permanent") {
			t.Fatal(c.ID)
		}
		n++
	}
	if n != 20 {
		t.Fatal(n)
	}
	for _, pair := range [][2]string{{"ВРЕМЕННО, до утра", "навсегда!"}, {"на постоянной основе", "на время ремонта"}, {"навсегда", "временно"}} {
		d := Draft{Claims: []Claim{{Quote: pair[0], Text: pair[1]}}}
		if !durationConflict(d) {
			t.Fatal(pair)
		}
		d.Title, d.Claims[0].Text = pair[1], "Изменили маршрут."
		if !durationConflict(d) {
			t.Fatal(pair)
		}
	}
}
