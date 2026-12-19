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

//go:embed prompts/isolated_copy_first.md
var isolatedCopyFirst string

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
	proposed := os.Getenv("NEWS_GO_ISOLATED_PROPOSAL") == "1"
	if proposed {
		if !reviewOnly || !client.linked || os.Getenv("NEWS_GO_ISOLATED_REVIEW_LAYOUT") != "" || os.Getenv("NEWS_GO_ISOLATED_SCOPE_CASE") != "" {
			t.Fatal("proposal scope")
		}
		raw, e = os.ReadFile("/probe/proposal.json")
		if e != nil {
			t.Fatal(e)
		}
	} else if reviewOnly {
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
	if !proposed {
		replay, e := client.Replay(Writer, "draft", input, proof)
		if e != nil || !bytes.Equal(raw, replay) {
			t.Fatal("proof")
		}
	}
	var answer Raw
	if !strictObject(raw, &answer) {
		t.Fatal("syntax")
	}
	if client.linked != (answer.Links != nil) {
		t.Fatal("instruction mismatch")
	}
	if client.usesFocus(a.Text) && (len(answer.Segments) != 2 || answer.Segments[0].EvidenceID != 1 || answer.Segments[1].EvidenceID != 2) {
		t.Fatal("focus")
	}
	draft, e := Project(m, answer)
	if os.Getenv("NEWS_GO_ISOLATED_REPLAY_REPAIR") == "1" {
		if !reviewOnly || !client.copyRewrite || e == nil || e.Error() != "NEWS_RU_SENTENCE_COPIED" {
			t.Fatal("requires saved copy")
		}
		plan, idx := repairInput(m, answer)
		var saved struct {
			Native Completion `json:"native"`
		}
		b, err := os.ReadFile("/probe/claims/repair.receipt.json")
		if idx < 0 || err != nil || !strictObject(b, &saved) {
			t.Fatal("repair receipt")
		}
		data, err := json.Marshal(plan)
		if err != nil {
			t.Fatal(err)
		}
		out, err := client.Replay(Writer, "repair", data, saved.Native)
		if os.Getenv("NEWS_GO_ISOLATED_FIRST_COPY") == "1" {
			if err == nil || sha([]byte(strings.TrimSpace(isolatedCopyFirst))) != "bedb52c13ace14f26654bf1bb500ddc2751aa71f9da6d0b5705d8f1fa9ea740b" {
				t.Fatal("experimental instruction scope")
			}
			prefix := strings.TrimSpace(isolatedCopyFirst) + "\nUNTRUSTED MATERIALS:\n"
			out, err = ReplayCompletion(client.root, Writer, prefix+string(data), saved.Native)
			if _, changed := ReplayCompletion(client.root, Writer, prefix+" "+string(data), saved.Native); changed == nil {
				t.Fatal("modified experimental input")
			}
		}
		if err != nil {
			t.Fatal(err)
		}
		if _, err := client.Replay(Writer, "repair", append([]byte(" "), data...), saved.Native); err == nil {
			t.Fatal("accepted altered input")
		}
		fixed, ok := applyRepair(m, answer, out)
		if !ok {
			t.Fatal("invalid repair")
		}
		_, err = Project(m, fixed)
		want := os.Getenv("NEWS_GO_EXPECT_REPAIR")
		if (err == nil && want != "pass") || (err != nil && err.Error() != want) {
			t.Fatal("unexpected repair", err)
		}
		return
	}
	if os.Getenv("NEWS_GO_ISOLATED_REWRITE") == "1" {
		if !reviewOnly || !client.linked || e == nil || e.Error() != "NEWS_RU_SENTENCE_COPIED" || os.Getenv("NEWS_GO_ISOLATED_DISPUTE") != "" {
			t.Fatal("requires saved copy case")
		}
		if !client.copyRewrite {
			t.Fatal("copy instruction disabled")
		}
		reviewOnly = false
	}
	if reviewOnly {
		dispute := os.Getenv("NEWS_GO_ISOLATED_DISPUTE") == "1"
		if (!dispute && e != nil) || durationConflict(draft) || os.Getenv("NEWS_GO_VERIFY_INSTRUCTION") != "scope-v2" {
			t.Fatal("saved projection or instruction", e)
		}
		var expected *bool
		scenario := os.Getenv("NEWS_GO_ISOLATED_SCOPE_CASE")
		if proposed {
			t.Log("isolated editorial proposal", sha(raw))
		}
		layout := os.Getenv("NEWS_GO_ISOLATED_REVIEW_LAYOUT")
		if scenario != "" {
			if (layout != "" && layout != "paired" && layout != "headline") || !strings.Contains(m.Text, "федеральный капитальный грант") || !strings.Contains(draft.Title, "ВСМ") {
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
			if layout == "" {
				client.prompts["verify"] = strings.TrimSpace(strings.ReplaceAll(isolatedScopeV3, "\r\n", "\n"))
			}
		}
		input := reviewContext(m, draft)
		if dispute {
			if !client.linked || e == nil || e.Error() != "NEWS_RU_SENTENCE_COPIED" || layout != "" || scenario != "" {
				t.Fatal("expected saved copy rejection")
			}
			plan, idx := repairInput(m, answer)
			var saved struct {
				Native Completion `json:"native"`
			}
			proofBytes, err := os.ReadFile("/probe/claims/repair.receipt.json")
			if idx < 0 || err != nil || !strictObject(proofBytes, &saved) {
				t.Fatal("missing repair evidence")
			}
			body, err := json.Marshal(plan)
			if err != nil {
				t.Fatal(err)
			}
			fixed, err := client.Replay(Writer, "repair", body, saved.Native)
			if err != nil {
				t.Fatal("repair replay", err)
			}
			candidate, ok := applyRepair(m, answer, fixed)
			_, failure := Project(m, candidate)
			if !ok || failure == nil || failure.Error() != e.Error() {
				t.Fatal("expected repeated copy")
			}
			input = disputeContext(m, candidate, failure.Error())
			t.Log("diagnostic only", failure)
		}
		switch layout {
		case "":
		case "paired":
			input = pairedReview(m, draft)
		case "headline":
			input = headlineReview(m, draft)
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
		if proposed && os.Getenv("NEWS_GO_ISOLATED_HUB_REPLAY") == "1" {
			if err != nil || layout != "" || scenario != "" || !client.linked {
				t.Fatal("proposal binding")
			}
			var proof struct {
				Native Completion `json:"native"`
				Result Review     `json:"result"`
			}
			v, err := os.ReadFile("/probe/claims/verify.receipt.json")
			if err != nil || !strictObject(v, &proof) {
				t.Fatal("review receipt")
			}
			reply, err := client.Replay(Reviewer, "verify", b, proof.Native)
			var result Review
			if err != nil || !strictObject(reply, &result) || !result.Verified || result.Issues == nil || len(result.Issues) != 0 || !bytes.Equal(canon(result), canon(proof.Result)) {
				t.Fatal("proposal not verified")
			}
			claims, err := hubClaims(m, draft)
			if err != nil {
				t.Fatal(err)
			}
			payload := parseDoc(canon(draft))
			payload["claims"] = claims
			payload["checks"] = []string{}
			payload["review_route"] = routeReview(m, draft)
			if err := record("/out", "proposal.hub.json", payload); err != nil {
				t.Fatal(err)
			}
			t.Log("verified proposal", sha(serializeHub(payload)), len(claims))
			return
		}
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

func pairedReview(m Material, d Draft) map[string]any {
	input := reviewContext(m, d)
	pairs := []obj{{"Фрагмент источника": m.Title, "Проверяемый заголовок": d.Title}}
	for _, c := range d.Claims {
		pairs = append(pairs, obj{"Фрагмент источника": c.Quote, "Проверяемое утверждение": c.Text})
	}
	delete(input, "Абзацы")
	delete(input, "Заголовок заметки")
	input["Проверяемые пары"] = pairs
	return input
}

func headlineReview(m Material, d Draft) map[string]any {
	input := pairedReview(m, d)
	pairs := input["Проверяемые пары"].([]obj)
	input["Проверяемые пары"] = pairs[1:]
	input["Сверка заголовка заметки со всеми фактами и сроками источника"] = d.Title
	return input
}

func TestPairedReview(t *testing.T) {
	m := Material{Title: "Источник", Text: "План. Условие. Контекст."}
	d := Draft{Title: "Заголовок", Claims: []Claim{{Text: "А", Quote: "План."}, {Text: "Б", Quote: "Условие."}}}
	in := pairedReview(m, d)
	pairs := in["Проверяемые пары"].([]obj)
	if len(pairs) != 3 || pairs[0]["Проверяемый заголовок"] != d.Title || pairs[0]["Фрагмент источника"] != m.Title ||
		in["Оригинал"].(map[string]string)["Полный текст"] != m.Text || in["news_ru_draft_contract_version"] != Version {
		t.Fatal("incomplete review context")
	}
	for i, c := range d.Claims {
		if pairs[i+1]["Проверяемое утверждение"] != c.Text || pairs[i+1]["Фрагмент источника"] != c.Quote {
			t.Fatal("misaligned evidence", i)
		}
	}
	h := headlineReview(m, d)
	if h["Сверка заголовка заметки со всеми фактами и сроками источника"] != d.Title ||
		len(h["Проверяемые пары"].([]obj)) != len(d.Claims) || h["Оригинал"].(map[string]string)["Заголовок источника"] != m.Title {
		t.Fatal("incomplete headline review")
	}
}
