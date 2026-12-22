package main

import (
	"os"
	"strings"
	"testing"
)

func TestBoundEvidence(t *testing.T) {
	read := func(p string) string {
		b, e := os.ReadFile(p)
		if e != nil {
			t.Fatal(e)
		}
		return strings.TrimSpace(strings.ReplaceAll(string(b), "\r\n", "\n"))
	}
	path := "../news-prepare-go/prompts/"
	prefix := read(path+"evidence_v1.md") + "\n" + read("../../profiles/prompts/NEWS_RU_DRAFT_V18.md")
	suffix := "\n" + read(path+"evidence_numeric.md")
	body := `{"news_ru_draft_contract_version":"news-ru-draft-segments-v18"}`
	run := func(model, prompt string) obj {
		req := obj{"model": model, "messages": []any{obj{"role": "user", "content": prompt}}, "response_format": obj{"type": "json_object"}}
		project(req, policy{models: map[string]int{reviewer: 512}})
		return req["response_format"].(obj)
	}
	for _, focus := range []string{"", "\n" + read(path+"evidence_focus.md")} {
		prompt := prefix + separator + body + focus + suffix
		for _, bad := range []string{prompt + "!", "!" + prompt, strings.Replace(prompt, "v18", "v17", 1), prefix + separator + body + "\nunknown" + suffix} {
			if run(writer, bad)["type"] != "json_object" {
				t.Fatal("unbound draft")
			}
		}
		if run(writer, prompt)["type"] != "json_schema" {
			t.Fatal("missing numeric schema")
		}
	}
	prompt := read(path+"verify_scope_v2.md") + strings.Replace(separator, "draft", "verify", 1) + body
	schema := run(reviewer, prompt)["json_schema"].(obj)
	if schema["name"] != "news_review_scope_v2" {
		t.Fatal("review schema")
	}
	if run(reviewer, "!"+prompt)["json_schema"].(obj)["name"] != "news_reviewer" {
		t.Fatal("legacy")
	}
}
