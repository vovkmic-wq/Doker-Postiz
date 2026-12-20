package prepare

import (
	"encoding/json"
	"os"
	"strings"
	"testing"
	"time"
)

func TestLeadContradictions(t *testing.T) {
	for _, s := range []string{
		"В Петербурге планируют построить мост\n\nПроект закрыт.",
		"В Гатчине провели концерт\n\nВ Выборге прошла выставка.",
		"В Гатчине провели концерт\n\nВ Выборге прошёл концерт.",
		"В Петербурге начали строить мост при условии получения разрешения.",
		"В Выборге могут продлить улицу Лесную\n\nПроект школы представили на обсуждение.",
	} {
		title, _, _ := strings.Cut(s, "\n")
		m := Material{Title: title, Text: s, URL: "https://max.ru/example/1"}
		if extractFacts(m).validFor(m) {
			t.Error("unconfirmed event", s)
		}
	}
}

func TestLeadBudgetAndEvidence(t *testing.T) {
	title := "В Невском районе могут продлить улицу Крыленко"
	m := Material{ID: "test", Title: title, URL: "https://t.me/local/1", Text: title + "\n\nНовый отрезок планируют проложить от проспекта до набережной. Его длина составит около 700 м."}
	f := extractFacts(m)
	parts, _ := numberedSource(m.Text, false)
	meta := parseDoc(canon(selectiveDraftContext(m, parts, obj{})))
	before := string(canon(meta))
	out, e := f.render("draft", "instructions\nTask type: draft\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n", meta)
	if e != nil || before != string(canon(meta)) || !strings.Contains(out, `"max_segments":1`) || !strings.Contains(out, "[[1]]") || strings.Contains(out, "700") || strings.Contains(out, title) {
		t.Fatal("wrong projection", e)
	}
	text := "Улицу Крыленко в Невском районе могут продлить."
	d := Draft{Title: "В Невском районе улицу Крыленко могут продлить", Claims: []Claim{{text, title, m.ID}}, Support: [][]Support{{{1, title}}}}
	if !f.supports(d) {
		t.Fatal("lost qualified claim")
	}
	d.Support[0][0].ID = 2
	if f.supports(d) {
		t.Fatal("unseen evidence")
	}
	d.Support[0][0].ID = 1
	d.Claims[0].Text = "Улицу Крыленко уже продлили."
	if f.supports(d) {
		t.Fatal("plan became completion")
	}
}

func TestFrozenInboxLeads(t *testing.T) {
	path := os.Getenv("NEWS_GO_LEADS")
	if path == "" {
		t.Skip("requires private inbox fixture")
	}
	b, e := os.ReadFile(path)
	var rows []Material
	if e != nil || sha(b) != os.Getenv("NEWS_GO_LEADS_SHA256") || json.Unmarshal(b, &rows) != nil || len(rows) != 3 {
		t.Fatal("input")
	}
	for i, m := range rows {
		if completeFacts(m).validFor(m) {
			t.Fatal("old failure not reproduced")
		}
		f := extractFacts(m)
		if !f.validFor(m) || len(f.rows) != 1 {
			t.Errorf("unresolved row %d", i)
			continue
		}
		if i < 2 && (f.rows["1"]["event"] != "продлить" || f.rows["1"]["qualifier"] != "могут") {
			t.Fatal("plan status lost")
		}
		if i == 2 && f.rows["1"]["event"] != "устроили" {
			t.Fatal("event")
		}
	}
}

func TestInboxLeadFacts(t *testing.T) {
	for _, c := range []struct{ title, body, event, qual string }{
		{"В Невском районе могут продлить улицу Крыленко", "Новый отрезок планируют проложить от проспекта до набережной. Его длина составит около 700 м. Это следует из проекта постановления правительства Петербурга.", "продлить", "могут"},
		{"🎅 В семейном МФЦ в Ленобласти устроили новогодний праздник с Дедом Морозом", "В гости к детям и родителям в центр «Дом» приехал Дед Мороз. Он поздравил собравшихся с Новым годом.\n\nФото: администрация", "устроили", ""},
		{"В Выборге планируют построить школу", "Проект школы представили на обсуждение.\n\nФото: редакция", "построить", "планируют"},
	} {
		m := Material{ID: "test", Title: c.title, Text: c.title + "\n\n" + c.body, URL: "https://t.me/regional/1", Published: time.Now(), Language: "ru"}
		f := extractFacts(m)
		if !f.validFor(m) || len(f.rows) != 1 || f.rows["1"]["event"] != c.event || str(f.rows["1"]["qualifier"]) != c.qual {
			t.Errorf("unresolved %s", c.event)
			continue
		}
		for _, tail := range []string{" Это не подтверждено.", " Позже власти опровергли сообщение.", " Планы отменили.", " Решение зависит от финансирования.", " Но только при условии одобрения.", " Уточнение: это произошло в другом городе."} {
			bad := m
			bad.Text += tail
			if extractFacts(bad).validFor(bad) {
				t.Errorf("ignored caveat %s", tail)
			}
		}
		bad := m
		bad.Title = "Другой заголовок"
		if extractFacts(bad).validFor(bad) {
			t.Fatal("displaced lead")
		}
		if strings.Contains(string(canon(f.rows)), c.body) {
			t.Fatal("body leaked")
		}
	}
}
