package prepare

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"testing"
	"time"
)

// Both arms receive identical immutable source and candidate data. Expected
// labels are only used after the decision. There is no sender or database.
func TestCompareReview(t *testing.T) {
	mode := os.Getenv("NEWS_GO_COMPARE_REVIEW")
	if mode == "" {
		t.Skip("requires isolated OpenCode")
	}
	if mode != "all" && mode != selectiveMode {
		t.Fatal("mode")
	}
	t.Setenv("NEWS_GO_REVIEW_HOLDOUT", "1")
	t.Setenv("NEWS_GO_REVIEW_EXTRA", "1")
	data, err := os.ReadFile("/runtime/data/opencode-runtime/access.json")
	var access struct{ Password string }
	if err != nil || json.Unmarshal(data, &access) != nil || access.Password == "" {
		t.Fatal("access")
	}
	client, err := NewOpenCode("/probe", "/runtime/data/opencode-runtime", "http://127.0.0.1:4108", "opencode", access.Password, &journal{})
	if err != nil {
		t.Fatal(err)
	}
	// Only the isolated comparison can opt into this candidate instruction.
	switch os.Getenv("NEWS_GO_COMPARE_INSTRUCTION") {
	case "":
	case "scope-v2":
		if client.prompts["verify"] != scopeInstruction() {
			t.Fatal("scope-v2 must use the pinned client instruction")
		}
	case "scope-v1":
		client.prompts["verify"] = "Проверяй только утверждения заметки. Не требуй сведений, отсутствующих в обоих текстах, и большей точности, чем дал источник. Одинаковый месяц без дня достаточен, если обе стороны указывают этот месяц и ту же точку отсчёта. Планы нельзя выдавать за состоявшееся событие. Оценивай действие и объект вместе. Возобновление работы можно описать словами «снова работает». При подсчёте перевезённых людей допустимо общее слово «человек» вместо обозначения их роли, если сохранены действие, группа, период и граница количества. Не допускай замены одной группы другой или числа поездок числом людей.\n" + client.prompts["verify"]
	default:
		t.Fatal("unknown comparison instruction")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Minute)
	defer cancel()
	start := time.Now()
	calls, missed, falseReject := 0, 0, 0
	for _, c := range append(ordinaryCases(), reviewCases()...) {
		m, d := routeCase(c)
		m.Published = time.Unix(1796144744, 0).UTC()
		contextData := reviewContext(m, d)
		switch os.Getenv("NEWS_GO_ISOLATED_REVIEW_LAYOUT") {
		case "":
		case "paired", "headline":
			if client.prompts["verify"] != scopeInstruction() {
				t.Fatal("paired review requires scope-v2")
			}
			contextData = pairedReview(m, d)
			if os.Getenv("NEWS_GO_ISOLATED_REVIEW_LAYOUT") == "headline" {
				contextData = headlineReview(m, d)
			}
		default:
			t.Fatal("unknown comparison layout")
		}
		input, err := json.Marshal(contextData)
		if err != nil {
			t.Fatal(err)
		}
		route := ReviewRoute{"required", "baseline"}
		before := time.Now()
		if durationConflict(d) {
			route = ReviewRoute{"blocked", "duration_conflict"}
		} else if mode == selectiveMode {
			route = routeReview(m, d)
		}
		entry := obj{"case": c.ID, "input_sha256": sha(input), "decision": route,
			"verify_instruction_sha256": sha([]byte(client.prompts["verify"]))}
		if err = record("/probe/claims", c.ID+".intent.json", entry); err != nil {
			t.Fatal(err)
		}
		accepted := false
		if route.Mode == "required" {
			calls++
			var proof Completion
			raw, e := client.Generate(ctx, Reviewer, "verify", input, &proof)
			if e != nil {
				t.Fatal(c.ID, e)
			}
			replay, e := client.Replay(Reviewer, "verify", input, proof)
			var result Review
			if e != nil || !bytes.Equal(raw, replay) || !strictObject(raw, &result) || result.Issues == nil || result.Verified != (len(result.Issues) == 0) {
				t.Fatal(c.ID, "protocol")
			}
			entry["native"] = proof
			entry["result"] = result
			accepted = result.Verified
		} else if route.Mode == "skipped" {
			accepted = true
		} else if route.Mode != "blocked" {
			t.Fatal("unknown route")
		}
		entry["elapsed_us"] = time.Since(before).Microseconds()
		entry["accepted"] = accepted
		entry["expected"] = c.Expected
		if err = record("/probe/claims", c.ID+".receipt.json", entry); err != nil {
			t.Fatal(err)
		}
		if accepted && !c.Expected {
			missed++
		}
		if !accepted && c.Expected {
			falseReject++
		}
		t.Log(c.ID, route.Mode, accepted)
	}
	t.Log(fmt.Sprintf("mode=%s calls=%d missed=%d false_reject=%d elapsed=%s", mode, calls, missed, falseReject, time.Since(start)))
	if missed > 0 || falseReject > 0 {
		t.Error("review discrepancies")
	}
}
