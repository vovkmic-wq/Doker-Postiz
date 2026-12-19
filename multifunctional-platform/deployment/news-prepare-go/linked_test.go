package prepare

import (
	"encoding/json"
	"os"
	"strings"
	"testing"
	"time"
)

func TestLinkedShort(t *testing.T) {
	if !validLinkedPrompts() {
		t.Fatal("pins")
	}
	m := Material{ID: "test", URL: "https://example.org/", Published: time.Now(), Text: "В 2027 году валидаторы планируют установить на всех городских железнодорожных станциях и платформах."}
	a := Raw{Title: "На станциях планируют установить валидаторы", Decision: "accept", Reasons: []string{}, Payload: map[string]int{}, Confidence: .95, Links: [][]int{{1}}, Segments: []Segment{{"Единый билет введут в 2027 году.", 1}}}
	if _, err := Project(m, a); err != quoteErr {
		t.Fatal(err)
	}
	input, i := repairInput(m, a)
	if i != 0 || input["failure"] != quoteErr.Error() {
		t.Fatal(input)
	}
	b, ok := applyRepair(m, a, []byte(`{"text":"На станциях в 2027 году планируют установить валидаторы."}`))
	if !ok || b.Segments[0] == a.Segments[0] {
		t.Fatal()
	}
	d, err := Project(m, b)
	if err != nil || len(d.Claims) != 1 || d.Support[0][0].Quote != m.Text {
		t.Fatal(err)
	}
	for _, ids := range [][]int{{1, 1}, {1, 2}, {2}, {}} {
		b.Links = [][]int{ids}
		if _, err := Project(m, b); err == nil {
			t.Fatal(ids)
		}
	}
}
func TestLinkedArchive(t *testing.T) {
	if os.Getenv("ARCHIVE_STDIN") != "1" {
		t.Skip("requires isolated archive")
	}
	var cases [][2]json.RawMessage
	if json.NewDecoder(os.Stdin).Decode(&cases) != nil || len(cases) != 3 {
		t.Fatal()
	}
	for i, c := range cases {
		var a Raw
		m := Material{ID: "test", URL: "https://example.org/", Published: time.Now()}
		if json.Unmarshal(c[1], &m.Text) != nil || !strictObject(c[0], &a) {
			t.Fatal()
		}
		_, before := Project(m, a)
		a.Links = [][]int{{a.Segments[0].EvidenceID}, {a.Segments[1].EvidenceID}}
		if i == 2 {
			a.Links[1] = []int{19, 20, 32}
		}
		if i == 1 {
			a.Links[1] = []int{1}
			a.Segments[1].EvidenceID = 1
		}
		d, after := Project(m, a)
		t.Log(i, before, after)
		if i == 2 {
			if before != quoteErr || after != nil || len(d.Support[1]) != 3 {
				t.Error("multi")
			}
			continue
		}
		if after == nil {
			t.Error("unsafe acceptance")
		}
		if i == 0 {
			if !strings.Contains(m.Text, "200") {
				t.Fatal()
			}
			_, idx := repairInput(m, a)
			if idx != 1 {
				t.Error("wrong repair", idx)
			}
		}
	}
}
