package main

import (
	"os"
	"reflect"
	"strings"
	"testing"
)

func TestLinkedSchema(t *testing.T) {
	props := linkedFormat()["json_schema"].(obj)["schema"].(obj)["properties"].(obj)
	for _, name := range []string{"segments", "evidence_ids"} {
		field := props[name].(obj)
		if field["minItems"] != 1 || field["maxItems"] != 1 {
			t.Fatal(name)
		}
	}
	if props["evidence_ids"].(obj)["items"].(obj)["maxItems"] != 3 {
		t.Fatal("evidence count")
	}
	raw, e := os.ReadFile("../news-prepare-go/prompts/linked_draft.md")
	if e != nil {
		t.Fatal(e)
	}
	for _, suffix := range []string{"", "x"} {
		m := obj{"model": writer, "response_format": obj{"type": "json_object"}, "messages": []any{obj{"role": "user", "content": strings.TrimSpace(string(raw)) + suffix + separator + `{"news_ru_draft_contract_version":"news-ru-draft-segments-v18"}`}}}
		project(m, policy{})
		if reflect.DeepEqual(m["response_format"], linkedFormat()) != (suffix == "") {
			t.Fatal("instruction pin")
		}
	}
	if formats["2"].(obj)["json_schema"].(obj)["name"] != "news_short_draft" {
		t.Fatal("shared schema mutated")
	}
}
