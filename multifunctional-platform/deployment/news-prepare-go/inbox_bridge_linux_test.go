package prepare

import (
	"strings"
	"testing"
	"time"
)

// Synthetic vectors from news_ingest_reader.verified_event / version_poll_id.
// They include the versioned raw capture digest and MAX millisecond precision.
func TestInboxReaderToWriter(t *testing.T) {
	for _, tc := range []struct{ kind, origin, slug, stamp, raw, uid string }{
		{"telegram", "https://t.me", "11", "2026-12-20T13:00:00Z", "sha256:cf5cb6387ae14f17bb05e97b25a94f17a7f4c436b58805b0829c04ec8ac91803", "8b17c08d-a4ad-8016-95c0-f63d6e931112"},
		{"max", "https://max.ru", "AAAAAAAAAAs", "2026-12-20T13:00:00.001000Z", "sha256:94d1f4520eb636140e37fd13e4d728239f7ead06199c5f778a2b9c11141e3aeb", "baa58b8b-80e0-85e9-a854-6814eec7b571"},
	} {
		base := tc.origin + "/daily"
		link := base + "/" + tc.slug
		h := strings.Repeat("b", 64)
		ref := "sha256:" + h
		page := obj{"completeness": "complete", "contract": "SourceObservation/v1", "cursor": "news-ingest:" + tc.kind + ":daily:-42:11:created:aaaaaaaaaaaaaaaa", "fetched_at": tc.stamp, "instance_id": "test-instance", "parser_version": "news-ingest-inbox-v1", "published_at": tc.stamp, "raw_hash": tc.raw, "rights": obj{"basis": "synthetic test grant", "evidence_hashes": []any{ref}, "status": "verified"}, "source_id": "daily", "url": link}
		policy := obj{"origin": tc.origin, "path_prefixes": []any{"/daily/"}}
		reg := obj{"source_id": "daily", "kind": tc.kind, "url": base, "enabled": false, "external_chat_id": "-42", "article_url_policy": policy, "rights": obj{"status": "verified", "evidence_hashes": []any{h}, "allowed_uses": []any{"summary"}}}
		permit := obj{"contract": "facts-v1", "evidence_ref": ref, "automatic_read": true, "ai_processing": true, "original_report": true}
		native := obj{"id": "daily", "type": tc.kind, "enabled": true, "endpoint": base, "external_chat_id": "-42", "article_url_policy": policy, "rights": obj{"fact_use": permit, "verified": true, "allow_storage": true, "allow_derivative": true, "evidence_ref": ref}}
		binding := RegistryBinding{Source: "daily", Endpoint: base, SourceConfig: reg}
		digest := sourceHash(page)
		if !validSourcePage(page, "test-instance", "daily", digest) || !inboxPage(reg, page, link, "11", tc.uid, digest) ||
			!channelBinding(native, reg) || !factPermission(binding, native) {
			t.Fatal(tc.kind, "input binding")
		}
		stamp, err := time.Parse(time.RFC3339Nano, tc.stamp)
		if err != nil {
			t.Fatal(err)
		}
		m := Material{ID: "11", Text: "В Петербурге запустили 2 автобуса.", URL: link, Published: stamp, Language: "ru"}
		m.Title = m.Text
		parts, _ := Numbered(m.Text)
		c := OpenCode{linked: true, v3: true, legacyDraft: "draft", numericEvidence: true, facts: extractFacts(m)}
		prompt, err := c.renderRequest(Writer, "draft", canon(selectiveDraftContext(m, parts, obj{"geography": []string{"Петербург"}})))
		if err != nil || !strings.Contains(prompt, "2 автобуса") || strings.Contains(prompt, m.Text) || strings.Contains(prompt, m.URL) {
			t.Fatal(tc.kind, "writer view", err)
		}
	}
}
