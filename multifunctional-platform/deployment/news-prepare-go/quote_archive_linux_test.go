package prepare

import (
	"encoding/json"
	"os"
	"strconv"
	"strings"
	"testing"
)

// Only project a literal unique quote spanning whole consecutive source
// fragments. Never substitute a larger passage or resolve by similarity.
func archiveQuoteLinks(text, q string) []int {
	if q == "" || strings.Index(text, q) < 0 || strings.Index(text, q) != strings.LastIndex(text, q) {
		return nil
	}
	parts, e := numberedSource(text, false)
	if e != nil {
		return nil
	}
	for i := 1; i <= len(parts); i++ {
		span := ""
		var ids []int
		for j := i; j <= len(parts) && j < i+3; j++ {
			span += parts[strconv.Itoa(j)]
			ids = append(ids, j)
			if strings.TrimSpace(span) == q {
				return ids
			}
		}
	}
	return nil
}

func adaptArchiveQuote(r archivedAnswer) (archivedAnswer, string) {
	m := r.Source
	if strings.TrimSpace(m.ID) == "" || !sourceURL(m.URL) {
		return r, "source"
	}
	var current Raw
	if strictObject(r.Answer, &current) {
		return r, "current"
	}
	var old struct {
		Title    string `json:"title"`
		Segments []struct {
			Text      string  `json:"text"`
			Quote     string  `json:"quote"`
			ID        *string `json:"source_id,omitempty"`
			URL       *string `json:"url,omitempty"`
			SourceURL *string `json:"source_url,omitempty"`
		} `json:"segments"`
		Decision   string         `json:"decision"`
		Confidence float64        `json:"confidence"`
		Reasons    []string       `json:"reason_codes"`
		Payload    map[string]int `json:"payload"`
		URL        *string        `json:"url,omitempty"`
	}
	if !strictObject(r.Answer, &old) || len(old.Segments) == 0 {
		return r, "other_schema"
	}
	if old.URL != nil && *old.URL != m.URL {
		return r, "url"
	}
	a := Raw{Title: old.Title, Decision: old.Decision, Confidence: old.Confidence, Reasons: old.Reasons, Payload: old.Payload}
	for _, x := range old.Segments {
		if x.ID != nil && *x.ID != m.ID {
			return r, "id"
		}
		if x.URL != nil && *x.URL != m.URL || x.SourceURL != nil && *x.SourceURL != m.URL {
			return r, "url"
		}
		ids := archiveQuoteLinks(m.Text, x.Quote)
		if len(ids) == 0 {
			return r, "quote"
		}
		a.Segments = append(a.Segments, Segment{Text: x.Text, EvidenceID: ids[0]})
		a.Links = append(a.Links, ids)
	}
	b, e := json.Marshal(a)
	if e != nil {
		return r, "marshal"
	}
	r.Answer = b
	return r, "mapped"
}

func TestArchiveQuoteIdentity(t *testing.T) {
	const src = "Первая фраза. Следующая фраза."
	if len(archiveQuoteLinks(src, src)) != 2 || archiveQuoteLinks(src, "фраза.") != nil || archiveQuoteLinks(src, "Первая") != nil || archiveQuoteLinks(src+" "+src, src) != nil {
		t.Fatal("quote boundaries")
	}
	const raw = `{"title":"Тема","segments":[{"text":"Текст","quote":"Первая фраза.","source_id":"A","source_url":"https://example.org/a"}],"decision":"accept","confidence":1,"reason_codes":[],"payload":{}}`
	for _, tc := range []struct{ id, url, want string }{{"A", "a", "mapped"}, {"B", "a", "id"}, {"A", "b", "url"}} {
		r := archivedAnswer{Source: Material{ID: tc.id, URL: "https://example.org/" + tc.url, Text: src}, Answer: json.RawMessage(raw)}
		out, why := adaptArchiveQuote(r)
		if why != tc.want || string(r.Answer) != raw {
			t.Fatal(why)
		}
		if why == "mapped" {
			if _, why = adaptArchiveQuote(out); why != "current" {
				t.Fatal(why)
			}
		}
	}
}

func TestArchiveQuoteComparison(t *testing.T) {
	if os.Getenv("NEWS_GO_V3_LABELS") == "" {
		t.Skip("requires frozen private archive and labels")
	}
	read := func(k string, d any) {
		b, e := os.ReadFile(os.Getenv(k))
		if e != nil || sha(b) != os.Getenv(k+"_SHA256") || json.Unmarshal(b, d) != nil {
			t.Fatal("invalid frozen input", k)
		}
	}
	var rows []archivedAnswer
	var labels []editorialLabel
	read("NEWS_GO_V3_ARCHIVE", &rows)
	read("NEWS_GO_V3_LABELS", &labels)
	if len(labels) < 50 {
		t.Fatal("insufficient labels")
	}
	labelled := map[string]bool{}
	for _, l := range labels {
		labelled[l.ID] = true
	}
	score := func(name string, rs []archivedAnswer) {
		misses := map[string]int{}
		scores, err := compareLabels(rs, labels, misses)
		if err != "" {
			t.Fatal(err)
		}
		t.Logf("%s [total V2-auto V3-auto] %v correct held V3=%v", name, scores, misses)
		if scores["distorted"][2] != 0 {
			t.Error("V3 missed distortion")
		}
	}
	score("original", rows)
	projected := append([]archivedAnswer(nil), rows...)
	counts := map[string]int{}
	seen := map[string]bool{}
	for i, r := range rows {
		if seen[r.Source.URL] || !sourceURL(r.Source.URL) {
			t.Fatal("ambiguous source URL")
		}
		seen[r.Source.URL] = true
		if !labelled[r.Source.ID] {
			continue
		}
		out, why := adaptArchiveQuote(r)
		counts[why]++
		projected[i] = out
	}
	t.Logf("labelled mapping=%v", counts)
	score("quote projection", projected)
}
