package prepare

import (
	"context"
	"strings"
	"testing"
	"time"
)

func TestPublicChannelBinding(t *testing.T) {
	for _, tc := range []struct{ platform, origin, endpoint, id string }{
		{"telegram", "https://t.me", "https://t.me/s/daily", "41"},
		{"max", "https://max.ru", "https://max.ru/daily", "ABC_1"},
	} {
		policy := obj{"origin": tc.origin, "path_prefixes": []any{"/daily/"}}
		profile := tc.platform + "_public_v1"
		digest := strings.Repeat("a", 64)
		n := obj{"id": "daily", "type": "html", "enabled": true, "extraction_profile": profile, "article_url_policy": policy, "endpoint": tc.endpoint, "channel_ids": []any{"main"}, "rights": obj{"verified": true, "allow_storage": true, "allow_derivative": true, "evidence_ref": "sha256:" + digest}}
		r := obj{"source_id": "daily", "kind": "html", "enabled": false, "article_url_policy": policy, "url": tc.endpoint, "collector": obj{"extraction_profile": profile, "max_items_per_run": float64(10)}, "rights": obj{"status": "verified", "allowed_uses": []any{"summary"}, "evidence_hashes": []any{digest}}}
		b := RegistryBinding{Instance: "test", Source: "daily", Config: obj{"instance_id": "test", "profile": "news", "state": "paused", "pipeline": obj{"translation": "none"}, "topics": obj{"languages": []any{"ru"}}, "sources": []any{r}}}
		ch := obj{"publication": obj{"mode": "review"}}
		url := tc.origin + "/daily/" + tc.id
		if !supportedSource(n) || !b.match(ch, n) || !articleAllowed(n, url) {
			t.Fatal(tc.platform)
		}
		m := Material{Text: "В Выборге запустили 2 автобуса.", URL: url}
		client := &OpenCode{linked: true, v3: true}
		if !requiresFacts(n) || factPermission(b, n) || replayPolicy(client, m, true, b, n) {
			t.Fatal("missing facts grant permits full article")
		}
		model := &syntheticModel{}
		j := PGJournal{Store: RevisionStore{Native: n, Binding: b, Now: time.Now, Leader: &journal{}}, SelectiveReview: true}
		if err := j.Execute(context.Background(), model, Task{Source: m}); err != ErrScope || model.count != 0 || j.id != "" {
			t.Fatal("unapproved channel reached model")
		}
		grant := obj{"contract": "facts-v1", "evidence_ref": "sha256:" + digest, "automatic_read": true, "ai_processing": true, "original_report": true}
		asMap(n["rights"])["fact_use"] = grant
		if !factPermission(b, n) || replayPolicy(client, m, true, b, n) {
			t.Fatal("full article replay accepted")
		}
		client.facts = extractFacts(m)
		if !replayPolicy(client, m, true, b, n) {
			t.Fatal("fact-only replay refused")
		}
		grant["ai_processing"] = false
		if replayPolicy(client, m, true, b, n) {
			t.Fatal("revoked replay")
		}
		delete(asMap(n["rights"]), "fact_use")
		if replayPolicy(client, m, true, b, n) {
			t.Fatal("grant absent on replay")
		}
		c, ok := nativeChannel(n)
		if id, valid := c.post(url); !ok || !valid || id != tc.platform+":daily:"+tc.id {
			t.Fatal("external ID")
		}
		pages := map[string]bool{tc.endpoint: true}
		if c.validPages(pages, tc.endpoint, url) != (tc.platform == "telegram") {
			t.Fatal("preview-only")
		}
		pages[url] = true
		if c.validPages(pages, tc.endpoint, url) != (tc.platform == "max") || c.validPages(pages, tc.endpoint, url+"Z") {
			t.Fatal("detail")
		}
		pages[tc.origin+"/other/ABC12"] = true
		if c.validPages(pages, tc.endpoint, url) {
			t.Fatal("wrong channel")
		}
		for _, k := range []string{"verified", "allow_storage", "allow_derivative"} {
			asMap(n["rights"])[k] = false
			if b.match(ch, n) {
				t.Fatal(k)
			}
			asMap(n["rights"])[k] = true
		}
		n["type"] = "rss"
		if supportedSource(n) || b.match(ch, n) {
			t.Fatal("disguised as RSS")
		}
		n["type"] = "html"
		for _, link := range []string{url + "?x", url + "#x", url + "/", tc.origin + "/daily/0", tc.origin + "/daily/abc!", tc.origin + "/daily/%31", tc.origin + "/other/" + tc.id} {
			if articleAllowed(n, link) {
				t.Fatal(link)
			}
		}
		for k, v := range (obj{"kind": "rss", "enabled": true, "collector": obj{"extraction_profile": "general"}, "article_url_policy": obj{"origin": tc.origin, "path_prefixes": []any{"/"}}}) {
			old := r[k]
			r[k] = v
			if b.match(ch, n) {
				t.Fatal(k)
			}
			r[k] = old
		}
		n["extraction_profile"] = "generic"
		if b.match(ch, n) || articleAllowed(n, url) {
			t.Fatal("generic")
		}
	}
}
