package main

import (
	"encoding/json"
	"os"
	"strings"
	"testing"
)

func TestSelectiveV3Schema(t *testing.T) {
	raw, err := os.ReadFile("../news-prepare-go/prompts/selective_v3_draft.md")
	if err != nil {
		t.Fatal(err)
	}
	prefix := strings.TrimSpace(string(raw))
	for _, tc := range []struct{ head, ver, role string }{
		{prefix, "v18", "user"}, {prefix + "!", "v18", "user"},
		{prefix, "v17", "user"}, {prefix, "v18", "assistant"},
	} {
		content := tc.head + separator + `{"news_ru_draft_contract_version":"news-ru-draft-segments-` + tc.ver + `"}`
		m := obj{"model": writer, "response_format": obj{"type": "json_object"}, "messages": []any{obj{"role": tc.role, "content": content}}}
		project(m, policy{models: map[string]int{writer: 1024}})
		format := m["response_format"].(obj)
		if tc.head != prefix || tc.ver != "v18" || tc.role != "user" {
			if format["type"] != "json_object" || m["max_tokens"] != nil {
				t.Fatal("untrusted request projected")
			}
			continue
		}
		if format["type"] != "json_schema" {
			t.Fatal("selective-v3 missing schema")
		}
		if m["max_tokens"] != 512 {
			t.Fatal("missing selective cap")
		}
		for _, limit := range []int{200, 1024} {
			m["response_format"] = obj{"type": "json_object"}
			m["max_tokens"] = json.Number("180")
			project(m, policy{models: map[string]int{writer: limit}})
			if m["max_tokens"] != 180 {
				t.Fatal("request cap raised")
			}
			m["response_format"] = obj{"type": "json_object"}
			delete(m, "max_tokens")
			project(m, policy{models: map[string]int{writer: limit}})
			if m["max_tokens"] != min(512, limit) {
				t.Fatal("policy cap")
			}
		}
		props := format["json_schema"].(obj)["schema"].(obj)["properties"].(obj)
		for _, k := range []string{"segments", "evidence_ids"} {
			if props[k].(obj)["minItems"] != 1 || props[k].(obj)["maxItems"] != 3 {
				t.Fatal(k)
			}
		}
	}
}
