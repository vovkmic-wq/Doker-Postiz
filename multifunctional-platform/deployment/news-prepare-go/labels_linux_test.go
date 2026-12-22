package prepare

import (
	"encoding/json"
	"os"
	"strings"
	"testing"
)

type archivedAnswer struct {
	Source  Material
	Answer  json.RawMessage
	Receipt string
}
type editorialLabel struct {
	ID       string
	Expected string
	Reason   string
}

func compareLabels(rows []archivedAnswer, labels []editorialLabel, misses map[string]int) (map[string][3]int, string) {
	index := map[string]archivedAnswer{}
	for _, row := range rows {
		id := row.Source.ID
		if id == "" || index[id].Source.ID != "" {
			return nil, "ambiguous archive"
		}
		index[id] = row
	}
	seen := map[string]bool{}
	totals := map[string][3]int{}
	for _, label := range labels {
		row, ok := index[label.ID]
		m := row.Source
		if !ok || m.URL == "" || seen[m.URL] || m.Published.IsZero() || len(row.Receipt) != 64 || len(row.Answer) == 0 || string(row.Answer) == "null" || strings.TrimSpace(label.Reason) == "" {
			return nil, "invalid labelled observation"
		}
		seen[m.URL] = true
		switch label.Expected {
		case "correct", "distorted", "uncertain":
		default:
			return nil, "invalid expectation"
		}
		counts := totals[label.Expected]
		counts[0]++
		for i, v3 := range []bool{false, true} {
			var answer Raw
			// Malformed answers still count in the denominator of their labelled cohort.
			if !strictObject(row.Answer, &answer) {
				if v3 && label.Expected == "correct" {
					misses["schema"]++
				}
				continue
			}
			d, err := projectCurrent(m, answer, v3)
			if err == nil && d.Decision == "accept" && policyRoute(m, d, false, v3).Mode == "skipped" {
				counts[i+1]++
			} else if v3 && label.Expected == "correct" {
				reason := "projection"
				if err == nil {
					reason = policyRoute(m, d, false, v3).Reason
				} else if code := err.Error(); strings.HasPrefix(code, "NEWS_RU_") && !strings.ContainsAny(code, " \n\t:") {
					reason = code
				}
				misses[reason]++
			}
		}
		totals[label.Expected] = counts
	}
	return totals, ""
}

func TestLabelledArchive(t *testing.T) {
	if os.Getenv("NEWS_GO_V3_LABELS") == "" {
		t.Skip("requires private frozen labels and archive")
	}
	read := func(key string, out any) {
		b, e := os.ReadFile(os.Getenv(key))
		if e != nil || sha(b) != os.Getenv(key+"_SHA256") || json.Unmarshal(b, out) != nil {
			t.Fatal("invalid frozen input", key)
		}
	}
	var rows []archivedAnswer
	var labels []editorialLabel
	read("NEWS_GO_V3_ARCHIVE", &rows)
	read("NEWS_GO_V3_LABELS", &labels)
	misses := map[string]int{}
	scores, reason := compareLabels(rows, labels, misses)
	t.Logf("V3 correct held=%v", misses)
	if reason != "" {
		t.Fatal(reason)
	}
	t.Logf("first answer only, cohort=[total V2-auto V3-auto] %v", scores)
	c := scores["correct"]
	if len(labels) < 50 || c[0] == 0 || scores["distorted"][0] == 0 {
		t.Fatal("insufficient coverage")
	}
	if scores["distorted"][2] != 0 {
		t.Error("V3 missed a labelled distortion")
	}
	if c[2]*5 < c[0]*4 {
		t.Error("V3 first-answer coverage below 80 percent")
	}
}
