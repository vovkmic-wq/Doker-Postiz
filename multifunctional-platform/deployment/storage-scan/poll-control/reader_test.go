package main

import (
	"strings"
	"testing"
)

const profile = "sha256:12f254f299a66a64ef042f470a7f6c9ee448e15b810c8e08bc3bb32b0e064f2e"

func TestProfileArgument(t *testing.T) {
	t.Setenv("NEWS_PROFILE_REVISION", profile)
	for _, args := range [][]string{{"poll", "probe"}, {"poll", "probe", profile, "extra"}, {"poll", "probe", profile + "\n"}, {"poll", "probe", strings.ToUpper(profile)}, {"poll", "probe", "sha256:"}} {
		if _, err := profileArgument(args); err == nil {
			t.Fatal("unbound profile")
		}
	}
	if got, err := profileArgument([]string{"poll", "probe", profile}); err != nil || got != profile {
		t.Fatal(err)
	}
}

func TestDedicatedReaderPlan(t *testing.T) {
	hash := strings.Repeat("a", 64)
	for _, kind := range []string{"telegram", "max"} {
		reader := map[string]any{"contract": "news-ingest-v1", "evidence_hash": hash, "storage": true, "automatic_read": true}
		s := map[string]any{"kind": kind, "external_chat_id": "-1002", "inbox_reader": reader, "article_url_policy": map[string]any{}, "rights": map[string]any{"status": "verified", "evidence_hashes": []any{hash}, "allowed_uses": []any{"summary"}}}
		if err := planRights(s); err != nil {
			t.Fatal(kind, err)
		}
		for key, bad := range map[string]any{"contract": "other", "automatic_read": false, "storage": false, "evidence_hash": strings.Repeat("b", 64)} {
			old := reader[key]
			reader[key] = bad
			if planRights(s) == nil {
				t.Fatal("invalid binding", key)
			}
			reader[key] = old
		}
		delete(s, "inbox_reader")
		if planRights(s) == nil {
			t.Fatal("missing dedicated reader")
		}
	}
}
