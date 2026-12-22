package prepare

import (
	"context"
	_ "embed"
	"encoding/json"
	"os"
	"strings"
	"testing"
	"time"
)

//go:embed prompts/isolated_joint.md
var jointInstruction string

// Only synthetic input and the isolated loopback OpenCode service. No Hub or PG.
func TestIsolatedJointClassification(t *testing.T) {
	if os.Getenv("NEWS_GO_ISOLATED_JOINT") != "synthetic-v1" {
		t.Skip("isolated OpenCode required")
	}
	var access struct{ Password string }
	data, err := os.ReadFile("/runtime/data/opencode-runtime/access.json")
	if err != nil || json.Unmarshal(data, &access) != nil || access.Password == "" {
		t.Fatal("access")
	}
	client, err := NewOpenCode("/probe", "/runtime/data/opencode-runtime", "http://127.0.0.1:4108", "opencode", access.Password, &journal{})
	if err != nil {
		t.Fatal("client")
	}
	title := "В Петербурге откроется выставка трамваев"
	body := "В Санкт-Петербурге в субботу откроется выставка городского транспорта. В музее покажут старинные трамваи и расскажут об истории маршрутов Васильевского острова. Посетители смогут увидеть кабину водителя и узнать, как менялась система оплаты проезда. Выставка будет открыта с десяти утра до шести вечера. Вход свободный, на экскурсии нужна предварительная запись."
	material := obj{"id": "test", "title": title, "text": body, "language": "ru", "url": "https://example.invalid/test"}
	input := obj{"channel": obj{"theme": "События Петербурга", "geography": []string{"Санкт-Петербург", "Ленинградская область"}, "include_topics": []string{"транспорт", "культура"}, "exclude_topics": []string{"спорт"}, "language": "ru"}, "materials": []obj{material}}
	ctx, cancel := context.WithTimeout(context.Background(), 25*time.Minute)
	defer cancel()
	call := func(label, op string, v obj) []byte {
		b, _ := json.Marshal(v)
		instruction := client.prompts[op]
		if op == "language" {
			instruction = strings.TrimSpace(languagePrompt)
		}
		intent := obj{"input_sha256": sha(b), "instruction_sha256": sha([]byte(instruction))}
		if _, err := os.Stat("/probe/claims/" + label + ".intent.json"); err == nil {
			original, err := os.ReadFile("/probe/claims/" + label + ".intent.json")
			if err != nil || sha(canon(parseDoc(original))) != sha(canon(intent)) {
				t.Fatal(label, "intent mismatch")
			}
			var saved struct {
				Native Completion `json:"native"`
			}
			data, err := os.ReadFile("/probe/claims/" + label + ".receipt.json")
			if err != nil || !strictObject(data, &saved) {
				t.Fatal(label, "unresolved")
			}
			raw, err := client.Replay(Writer, op, b, saved.Native)
			if err != nil {
				t.Fatal(label, "replay")
			}
			t.Log(label, "replayed")
			return raw
		} else if !os.IsNotExist(err) {
			t.Fatal(label, "stat")
		}
		if record("/probe/claims", label+".intent.json", intent) != nil {
			t.Fatal("intent")
		}
		var proof Completion
		start := time.Now()
		raw, e := client.Generate(ctx, Writer, op, b, &proof)
		if e != nil || record("/probe/claims", label+".receipt.json", obj{"native": proof}) != nil {
			t.Fatal(label, "generation")
		}
		t.Log(label, time.Since(start).Seconds(), proof.Prompt)
		return raw
	}
	language := call("language", "language", obj{"expected_language": "ru", "parser_signal": "ru", "title": title, "text": body})
	if !diagnosticValid(language) || parseDoc(language)["language"] != "ru" {
		t.Fatal("language")
	}
	for _, label := range []string{"classify", "joint"} {
		if label == "joint" {
			client.prompts["classify"] = strings.TrimSpace(jointInstruction)
		}
		raw := call(label, "classify", input)
		var v struct {
			Relevance float64 `json:"relevance"`
			Decision string `json:"decision"`
			Reason string `json:"reason"`
			Diagnosis json.RawMessage `json:"diagnosis,omitempty"`
		}
		if !strictObject(raw, &v) || v.Decision != "accept" || v.Relevance < 0.7 || v.Relevance > 1 || strings.TrimSpace(v.Reason) == "" {
			t.Fatal(label, "classification")
		}
		if label == "classify" && v.Diagnosis != nil {
			t.Fatal("unexpected baseline diagnosis")
		}
		if label == "joint" && (!diagnosticValid(v.Diagnosis) || parseDoc(v.Diagnosis)["language"] != "ru") {
			t.Fatal("joint diagnosis")
		}
		t.Log(label, v.Decision, v.Relevance)
	}
}
