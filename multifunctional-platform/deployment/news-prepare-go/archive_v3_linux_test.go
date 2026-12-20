package prepare

import (
	"encoding/json"
	"os"
	"strings"
	"testing"
)

// Frozen, private observation export. No DB, models, mutable claims or senders.
// Each array item has source (Material), optional answer (Raw) and receipt
// (verified receipt digest). The digest of the export is fixed before scoring.
func TestArchiveV3Routes(t *testing.T) {
	path := os.Getenv("NEWS_GO_V3_ARCHIVE")
	if path == "" {
		t.Skip("requires private archive and NEWS_GO_V3_ARCHIVE_SHA256")
	}
	buf, err := os.ReadFile(path)
	if err != nil || sha(buf) != os.Getenv("NEWS_GO_V3_ARCHIVE_SHA256") {
		t.Fatal("archive integrity")
	}
	var rows []struct {
		Source  Material
		Answer  json.RawMessage
		Receipt string
	}
	if json.Unmarshal(buf, &rows) != nil || len(rows) < 50 {
		t.Fatal("archive schema or size")
	}
	seenURL, seenID := map[string]bool{}, map[string]bool{}
	type counts struct{ Total, V2Required, V3Required int }
	var native, identity, distorted counts
	reasons := map[*counts]map[string]int{&native: {}, &identity: {}, &distorted: {}}
	score := func(stats *counts, m Material, d Draft) {
		stats.Total++
		for i, r := range []ReviewRoute{policyRoute(m, d, false, false), policyRoute(m, d, false, true)} {
			if r.Reason == "" || (r.Mode != "required" && r.Mode != "skipped") {
				t.Fatal("unknown route")
			}
			if r.Mode == "required" {
				if i == 0 {
					stats.V2Required++
				} else {
					stats.V3Required++
					reasons[stats][r.Reason]++
				}
			}
		}
	}
	invalid := 0
	for i, row := range rows {
		m := row.Source
		if m.ID == "" || m.URL == "" || m.Published.IsZero() || seenURL[m.URL] || seenID[m.ID] {
			t.Fatal("invalid or duplicate source", i)
		}
		seenURL[m.URL], seenID[m.ID] = true, true
		if len(row.Answer) > 0 && string(row.Answer) != "null" {
			if len(row.Receipt) != 64 {
				t.Fatal("missing receipt", i)
			}
			var a Raw
			if !strictObject(row.Answer, &a) {
				invalid++
			} else if d, e := projectNew(m, a); e != nil {
				invalid++
			} else {
				score(&native, m, d)
			}
		}
		// Routing-only controls. Exact excerpts are intentionally not passed off
		// as publishable rewrites. A contradiction must never skip review.
		parts, err := numberedSource(m.Text, false)
		q := strings.TrimSpace(parts["1"])
		if err != nil || len(strings.Fields(q)) < 4 || !sentence.MatchString(q) {
			continue
		}
		d := Draft{Title: strings.TrimRight(q, ".!?"), Body: q + footer(m.URL), Decision: "accept", Confidence: .99, Claims: []Claim{{q, q, m.ID}}}
		score(&identity, m, d)
		d.Body = "Это неверно: " + q
		d.Claims[0].Text = d.Body
		score(&distorted, m, d)
	}
	t.Logf("sources=%d projection_refused=%d Qwen=%+v identity=%+v contradiction=%+v", len(rows), invalid, native, identity, distorted)
	t.Logf("required V3 Qwen=%v identity=%v", reasons[&native], reasons[&identity])
	if native.Total == 0 || identity.Total < 50 || distorted.V3Required != distorted.Total {
		t.Fatal("coverage or unsafe route")
	}
}

func TestV3HoldoutRouting(t *testing.T) {
	t.Setenv("NEWS_GO_REVIEW_HOLDOUT", "1")
	t.Setenv("NEWS_GO_REVIEW_EXTRA", "1")
	valid, errors, v2, v3 := 0, 0, 0, 0
	for _, c := range append(ordinaryCases(), reviewCases()...) {
		m, d := routeCase(c)
		a, b := policyRoute(m, d, false, false), policyRoute(m, d, false, true)
		if !c.Expected {
			errors++
			if b.Mode != "required" {
				t.Errorf("unreviewed distortion %s", c.ID)
			}
			continue
		}
		valid++
		if a.Mode == "required" {
			v2++
		}
		if b.Mode == "required" {
			v3++
		}
	}
	t.Logf("synthetic correct=%d distortions=%d required on correct V2=%d V3=%d", valid, errors, v2, v3)
}
