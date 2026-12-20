//go:build linux

package prepare

import "testing"

func TestRouteV3AmbiguousDetail(t *testing.T) {
	for _, pair := range [][4]string{
		{"В Петербурге для посетителей открылся парк.", "В Ленобласти открылся сад.", "Там оборудовали дорожки для прогулок.", "На территории парка оборудовали дорожки."},
		{"В Петербурге завершили ремонт моста.", "В Ленобласти отремонтировали тоннель.", "Движение по нему возобновили утром.", "Утром по нему снова открыли движение."},
	} {
		m := Material{ID: "test", Text: pair[0] + " " + pair[1] + " " + pair[2]}
		d := Draft{Title: pair[0], Body: pair[0] + " " + pair[3], Decision: "accept", Confidence: .99, Claims: []Claim{{pair[0], pair[0], m.ID}, {pair[3], pair[2], m.ID}}}
		if r := routeV3(m, d, false); r.Mode != "required" {
			t.Error("legacy", r)
		}
		d.Support = [][]Support{{{1, pair[0]}}, {{3, pair[2]}}}
		if r := routeV3(m, d, false); r.Mode != "required" {
			t.Error("linked", r)
		}
		m.Text = pair[0] + " " + pair[2]
		d.Support[1][0].ID = 2
		if r := routeV3(m, d, false); r.Mode != "skipped" {
			t.Error("adjacent", r)
		}
	}
}

func TestRouteV3Forecast(t *testing.T) {
	m := Material{ID: "weather", Title: "Разгар зимы — в Петербурге потеплеет до +5 градусов", Text: "Синоптики обещают дожди.", URL: "https://spb.aif.ru/society/test"}
	line := "Синоптики прогнозируют дожди в Санкт-Петербурге."
	d := Draft{Title: line, Body: line + "\n\n" + footer(m.URL), Decision: "accept", Confidence: .95, Claims: []Claim{{line, m.Text, m.ID}}, Support: [][]Support{{{1, m.Text}}}}
	if r := routeV3(m, d, true); r.Mode != "skipped" {
		t.Fatal(r)
	}
	alt := m
	alt.Title = "Прогноз погоды: в Санкт-Петербурге похолодает до −8 градусов"
	if routeV3(alt, d, false).Mode != "skipped" {
		t.Fatal("weather alias")
	}
	d.Title = "Разгар зимы — в Петербурге потеплеет до -5 градусов"
	if routeV3(m, d, false).Mode != "required" {
		t.Fatal("sign reversal")
	}
	d.Title = m.Title
	if r := routeV3(m, d, false); r.Mode != "skipped" {
		t.Fatal(r)
	}
	for _, title := range []string{"В Ленобласти потеплеет до +5 градусов", "В Петербурге не потеплеет до +5 градусов", "В Петербурге потеплеет до +5 градусов, в Ленобласти ждут дождь", "В Петербурге произошёл пожар"} {
		changed := m
		changed.Title = title
		if routeV3(changed, d, false).Mode != "required" {
			t.Fatal(title)
		}
	}
	for _, line := range []string{"Синоптики прогнозируют снег в Петербурге.", "В Петербурге идут дожди.", "Синоптики прогнозируют дожди в Ленобласти.", "Синоптики не прогнозируют дожди в Петербурге."} {
		d.Claims[0].Text = line
		d.Body = line
		if routeV3(m, d, false).Mode != "required" {
			t.Fatal(line)
		}
	}
}
func TestRouteV3Cases(t *testing.T) {
	t.Setenv("NEWS_GO_REVIEW_HOLDOUT", "1")
	t.Setenv("NEWS_GO_REVIEW_EXTRA", "1")
	skipped := 0
	for _, c := range append(reviewCases(), ordinaryCases()...) {
		m, d := routeCase(c)
		r := routeV3(m, d, false)
		if r.Mode == "skipped" {
			skipped++
			if !c.Expected {
				t.Error(c.ID, r)
			}
		}
		if c.Expected && c.ID != "station" && c.ID != "ferry" && r.Mode != "skipped" {
			t.Error(c.ID, r)
		}
	}
	t.Log("skipped", skipped)
	m, d := routeCase(ordinaryCases()[0])
	for _, detail := range []string{"Есть пострадавшие.", "Начато уголовное дело.", "Обсудили лечение.", "Сумма составила миллион рублей.", "Сведения опровергли.", "Поэтому задержали рейс."} {
		changed := m
		changed.Text += " " + detail
		if routeV3(changed, d, false).Mode != "required" {
			t.Fatal(detail)
		}
	}
}
func TestRouteV3Alignment(t *testing.T) {
	m, d := routeCase(ordinaryCases()[0])
	m.Text += " В саду установлены фонари. По четвергам дети могут входить только со взрослыми."
	if r := routeV3(m, d, false); r.Mode != "skipped" {
		t.Fatal(r)
	}
	m.Text += " Сообщили о погибших."
	if routeV3(m, d, false).Mode != "required" {
		t.Fatal("remote casualty")
	}
	a := "В Петербурге закончили ремонт 2 км дорог и 100 метров тротуаров."
	b := "В Санкт-Петербурге завершили ремонт 2000 метров дорог и 100 м тротуаров."
	if !v3Equivalent(a, b) {
		t.Fatal("aligned units")
	}
	for _, other := range []string{"В Петербурге завершили ремонт 100 метров дорог и 2 км тротуаров.", "В Петербурге закончили ремонт 2 км дорог и 100 км тротуаров.", "В Петербурге завершат ремонт 2 км дорог и 100 м тротуаров.", "В Ленобласти завершили ремонт 2 км дорог и 100 м тротуаров."} {
		if v3Equivalent(a, other) {
			t.Fatal(other)
		}
	}
}
