package main

import (
	"bytes"
	"encoding/json"
	"strings"
	"testing"
)

const planTestCommand = "ABCDEF01-1234-5678-9876-123456789012"
const planTestRevision = "sha256:f3c1d2f9d8f4251c6d01e827c0ec4bfe9955fd56999bba54cb15bce18da51503"

// profiles/test_profile_activation.py profile_with_source with two feeds.
func planFixture() map[string]any {
	var p map[string]any
	if err := json.Unmarshal([]byte(`{
 "schema_version":1,"instance_id":"news-ru-production-vm113","profile":"news","timezone":"Europe/Moscow",
 "state":"paused","approval":{"mode":"manual"},
 "topics":{"include":["тема-заполнить"],"exclude":[],"languages":["ru","en"]},
 "pipeline":{"translation":"when_needed","independent_review":"required"},
 "freshness":{"poll_interval_seconds":300,"max_publish_age_seconds":7200},
 "publication":{"min_delivery_interval_seconds":3600,"missed_slot_policy":"skip","route_mode":"independent","targets":[]},
 "media":{"mode":"optional_licensed","image_generation_enabled":false,"video_generation_enabled":false},
 "budgets":{"max_parallel_preparations":1,"max_repair_attempts":2},
 "profile_options":{"event_clustering":true,"update_existing_event":true,"max_source_lag_seconds":900}
 }`), &p); err != nil {
		panic(err)
	}
	source := func(id, path string) map[string]any {
		return map[string]any{"source_id": id, "kind": "rss", "url": "https://example.org/" + path + ".xml", "enabled": false,
			"article_url_policy": map[string]any{"origin": "https://example.org", "path_prefixes": []string{"/news"}},
			"collector":          map[string]any{"max_items_per_run": 20, "language_hint": "auto", "full_text": true},
			"rights":             map[string]any{"status": "verified", "basis": "RSS <&> СПб", "evidence_hashes": []string{strings.Repeat("a", 64)}, "allowed_uses": []string{"summary"}}}
	}
	p["sources"] = []any{source("source-two", "two"), source("source-one", "feed")}
	return p
}

func TestPlanPython(t *testing.T) {
	raw, _ := json.MarshalIndent(planFixture(), "", " ")
	for state, want := range map[string]string{
		"polling": "93cab15651f392bfea483db5917cb11497f9d8daf7241c88059ff08944f00afd",
		"paused":  "5c23979a68e03379f036a410d0af7a422f4b7ab9e4f07ce0c64707148c0c09a4",
	} {
		ids := []string{}
		if state == "polling" {
			ids = []string{"source-two", "source-one"}
		}
		data, h, e := compilePlan(raw, planTestRevision, planTestCommand, " "+actor+" ", state, ids)
		if e != nil || h != want {
			t.Fatal(state, h, e)
		}
		var plan map[string]any
		if json.Unmarshal(data, &plan) != nil || !bytes.Equal(data, planJSON(plan)) || plan["plan_sha256"] != want {
			t.Fatal("wire")
		}
		delete(plan, "plan_sha256")
		if planDigest(plan) != h || len(ids) > 0 && ids[0] != "source-two" {
			t.Fatal("mutated")
		}
	}
	if string(planJSON("x\u2028\\u2029")) != "\"x\u2028\\\\u2029\"" {
		t.Fatal("separator")
	}
}

func TestPlanReject(t *testing.T) {
	for _, mode := range []string{"revision", "id", "empty", "duplicate", "unknown", "paused", "profile", "enabled", "rights", "kind", "hash", "use", "policy", "trailing"} {
		p := planFixture()
		s := planMap(p["sources"].([]any)[0])
		rights := planMap(s["rights"])
		ids := []string{"source-two"}
		state := "polling"
		switch mode {
		case "id":
			ids[0] = "?"
		case "empty":
			ids = nil
		case "duplicate":
			ids = append(ids, ids[0])
		case "unknown":
			ids[0] = "unknown"
		case "paused":
			state = "paused"
		case "profile":
			s["source_id"] = "source-one"
		case "enabled":
			s["enabled"] = true
		case "rights":
			rights["status"] = "unknown"
		case "kind":
			s["kind"] = "xml"
		case "hash":
			rights["evidence_hashes"] = []string{"!"}
		case "use":
			rights["allowed_uses"] = []string{"link"}
		case "policy":
			delete(s, "article_url_policy")
		}
		rev := "sha256:" + planDigest(p)
		raw := planJSON(p)
		if mode == "revision" {
			rev += "x"
		}
		if mode == "trailing" {
			raw = append(raw, '1')
		}
		if data, h, e := compilePlan(raw, rev, planTestCommand, actor, state, ids); e == nil || data != nil || h != "" {
			t.Fatal(mode)
		}
	}
}
