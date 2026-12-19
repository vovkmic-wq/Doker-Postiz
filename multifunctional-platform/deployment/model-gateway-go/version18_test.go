package main

import (
	"os"
	"reflect"
	"strings"
	"testing"
)

func TestV18PromptBinding(t *testing.T) {
	for _, v := range []string{"v17", "v18"} {
		raw, err := os.ReadFile("../../profiles/prompts/NEWS_RU_DRAFT_" + strings.ToUpper(v) + ".md")
		if err != nil {
			t.Fatal(err)
		}
		prompt := strings.TrimRight(strings.ReplaceAll(string(raw), "\r\n", "\n"), "\n\t ")
		for _, declared := range []string{"v17", "v18"} {
			for _, extra := range []string{"", "!"} {
				msg := obj{"role": "user", "content": prompt + extra + separator + `{"news_ru_draft_contract_version":"news-ru-draft-segments-` + declared + `"}`}
				body := obj{"model": writer, "messages": []any{msg}, "response_format": obj{"type": "json_object"}}
				project(body, policy{})
				want := any(obj{"type": "json_object"})
				if declared == v && extra == "" {
					want = formats["2"]
				}
				if !reflect.DeepEqual(body["response_format"], want) {
					t.Fatalf("prompt=%s declared=%s changed=%t", v, declared, extra != "")
				}
			}
		}
	}
}
