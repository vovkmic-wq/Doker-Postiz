package prepare

import (
	"bytes"
	"context"
	"encoding/json"
	"os"
	"strconv"
	"testing"
	"time"
)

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
	if err = record("/probe/claims", "draft.intent.json", obj{"input_sha256": sha(input)}); err != nil {
		t.Fatal(err)
	}
	var proof Completion
	raw, e := client.Generate(ctx, Writer, "draft", input, &proof)
	if e != nil {
		t.Fatal(e)
	}
	replay, e := client.Replay(Writer, "draft", input, proof)
	if e != nil || !bytes.Equal(raw, replay) {
		t.Fatal("proof")
	}
	if e = record("/probe/claims", "draft.receipt.json", obj{"native": proof}); e != nil {
		t.Fatal(e)
	}
	var answer Raw
	if !strictObject(raw, &answer) {
		t.Fatal("syntax")
	}
	if focusEvidence(a.Text) && (len(answer.Segments) != 2 || answer.Segments[0].EvidenceID != 1 || answer.Segments[1].EvidenceID != 2) {
		t.Fatal("focus")
	}
	draft, e := Project(m, answer)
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
