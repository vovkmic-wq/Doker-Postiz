package prepare

import (
	"bytes"
	"context"
	_ "embed"
	"encoding/json"
	"os"
	"strconv"
	"strings"
	"testing"
	"time"
)

//go:embed prompts/verify_scope_v3.md
var isolatedScopeV3 string

func TestIsolatedEvidence(t *testing.T) {
	if os.Getenv("NEWS_GO_ISOLATED_EVIDENCE") != "1" {
		t.Skip("requires isolated OpenCode")
	}
	data, err := os.ReadFile("/runtime/data/opencode-runtime/access.json")
	var access struct{ Password string }
	if err != nil || json.Unmarshal(data, &access) != nil || access.Password == "" {
		t.Fatal("access")
	}
	client, err := NewOpenCode("/probe", "/runtime/data/opencode-runtime", "http://127.0.0.1:4108", "opencode", access.Password, &journal{})
	if err != nil || client.legacyDraft == "" {
		t.Fatal("instruction", err)
	}
	input, e := os.ReadFile("/probe/input.json")
	var v struct {
		Materials []struct {
			ID, Title, URL, Language string
			Text                     map[string]string
			Published                float64 `json:"published_at"`
		}
	}
	if e != nil || json.Unmarshal(input, &v) != nil || len(v.Materials) != 1 {
		t.Fatal("source")
	}
	a := v.Materials[0]
	m := Material{a.ID, a.Title, "", a.URL, a.Language, time.Unix(int64(a.Published), 0)}
	for i := 1; i <= len(a.Text); i++ {
		m.Text += a.Text[strconv.Itoa(i)]
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Minute)
	defer cancel()
	var proof Completion
	var raw []byte
	reviewOnly := os.Getenv("NEWS_GO_ISOLATED_REVIEW_SAVED") == "1"
	if reviewOnly {
		var saved struct {
			Native Completion `json:"native"`
		}
		b, err := os.ReadFile("/probe/claims/draft.receipt.json")
		if err != nil || !strictObject(b, &saved) {
			t.Fatal("saved draft receipt")
		}
		proof = saved.Native
		raw, e = client.Replay(Writer, "draft", input, proof)
		if e != nil {
			t.Fatal("saved draft replay", e)
		}
	} else {
		if err = record("/probe/claims", "draft.intent.json", obj{"input_sha256": sha(input)}); err != nil {
			t.Fatal(err)
		}
		raw, e = client.Generate(ctx, Writer, "draft", input, &proof)
		if e != nil {
			t.Fatal(e)
		}
		if e = record("/probe/claims", "draft.receipt.json", obj{"native": proof}); e != nil {
			t.Fatal(e)
		}
	}
	replay, e := client.Replay(Writer, "draft", input, proof)
	if e != nil || !bytes.Equal(raw, replay) {
		t.Fatal("proof")
	}
	var answer Raw
	if !strictObject(raw, &answer) {
		t.Fatal("syntax")
	}
	if focusEvidence(a.Text) && (len(answer.Segments) != 2 || answer.Segments[0].EvidenceID != 1 || answer.Segments[1].EvidenceID != 2) {
		t.Fatal("focus")
	}
	draft, e := Project(m, answer)
	if reviewOnly {
		if e != nil || durationConflict(draft) || os.Getenv("NEWS_GO_VERIFY_INSTRUCTION") != "scope-v2" {
			t.Fatal("saved projection or instruction", e)
		}
		var expected *bool
		scenario := os.Getenv("NEWS_GO_ISOLATED_SCOPE_CASE")
		if scenario != "" {
			if os.Getenv("NEWS_GO_ISOLATED_REVIEW_LAYOUT") != "" || !strings.Contains(m.Text, "федеральный капитальный грант") || !strings.Contains(draft.Title, "ВСМ") {
				t.Fatal("unexpected comparison fixture")
			}
			accept := scenario == "original"
			expected = &accept
			switch scenario {
			case "original":
			case "invented-cause":
				draft.Title = "Никитин провёл совещание по ВСМ из-за сокращения гранта"
			default:
				t.Fatal("unknown comparison case")
			}
			client.prompts["verify"] = strings.TrimSpace(strings.ReplaceAll(isolatedScopeV3, "\r\n", "\n"))
		}
		input := reviewContext(m, draft)
		switch os.Getenv("NEWS_GO_ISOLATED_REVIEW_LAYOUT") {
		case "":
		case "source-first":
			input["1. Полный источник, включая справочные сведения"] = input["Оригинал"]
			input["2. Проверяемая краткая заметка"] = obj{
				"Заголовок": input["Заголовок заметки"],
				"Утверждения и подтверждающие фрагменты": input["Абзацы"],
			}
			delete(input, "Оригинал")
			delete(input, "Заголовок заметки")
			delete(input, "Абзацы")
		default:
			t.Fatal("unknown review layout")
		}
		b, err := json.Marshal(input)
		if err != nil || record("/probe/claims", "verify.intent.json", obj{"input_sha256": sha(b), "case": scenario, "instruction_sha256": sha([]byte(client.prompts["verify"]))}) != nil {
			t.Fatal("verify intent")
		}
		var receipt Completion
		out, err := client.Generate(ctx, Reviewer, "verify", b, &receipt)
		if err != nil {
			t.Fatal(err)
		}
		got, err := client.Replay(Reviewer, "verify", b, receipt)
		var result Review
		if err != nil || !bytes.Equal(out, got) || !strictObject(out, &result) || result.Issues == nil || result.Verified != (len(result.Issues) == 0) {
			t.Fatal("verify protocol")
		}
		if err := record("/probe/claims", "verify.receipt.json", obj{"native": receipt, "result": result}); err != nil {
			t.Fatal(err)
		}
		t.Logf("verified=%t issues=%d", result.Verified, len(result.Issues))
		if expected != nil && *expected != result.Verified {
			t.Fatal("unexpected verdict", scenario)
		}
		return
	}
	if input, idx := repairInput(m, answer); idx >= 0 && client.numericEvidence {
		b, _ := json.Marshal(input)
		if err = record("/probe/claims", "repair.intent.json", obj{"input_sha256": sha(b)}); err != nil {
			t.Fatal(err)
		}
		var completion Completion
		result, err := client.Generate(ctx, Writer, "repair", b, &completion)
		if err != nil {
			t.Fatal(err)
		}
		if err = record("/probe/claims", "repair.receipt.json", obj{"native": completion}); err != nil {
			t.Fatal(err)
		}
		got, err := client.Replay(Writer, "repair", b, completion)
		if err != nil || !bytes.Equal(got, result) {
			t.Fatal("repair replay")
		}
		changed, ok := applyRepair(m, answer, result)
		if !ok {
			t.Fatal("repair response")
		}
		draft, e = Project(m, changed)
	}
	if e != nil || durationConflict(draft) {
		t.Fatal("projection", e)
	}
}
