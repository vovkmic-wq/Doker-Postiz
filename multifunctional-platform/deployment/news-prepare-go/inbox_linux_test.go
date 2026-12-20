package prepare

import (
	"testing"
	"time"
)

func TestInboxEpochMatchesStoredMilliseconds(t *testing.T) {
	for i := int64(0); i < 1000; i++ {
		expected := time.UnixMilli(1798000000000 + i).UTC()
		value := float64(expected.UnixMilli()) / 1000
		got, ok := inboxPublished("max", value)
		if !ok || !expected.Equal(got) {
			t.Fatalf("%v vs %v", expected, got)
		}
		if _, ok := inboxPublished("telegram", value); ok != (i == 0) {
			t.Fatal("Telegram seconds", i)
		}
	}
	if _, ok := inboxPublished("max", 1798000000.000001); ok {
		t.Fatal("altered timestamp")
	}
}

func TestInboxPageEvidence(t *testing.T) {
	const digest = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	for _, x := range []struct{ kind, origin, slug string }{{"telegram", "https://t.me", "42"}, {"max", "https://max.ru", "AAAAAAAAACo"}} {
		r := obj{"kind": x.kind, "source_id": "daily", "external_chat_id": "-123", "url": x.origin + "/daily", "article_url_policy": obj{"origin": x.origin, "path_prefixes": []any{"/daily/"}}}
		link := x.origin + "/daily/" + x.slug
		p := obj{"url": link, "published_at": "2026-12-20T13:00:00Z", "completeness": "complete", "parser_version": "news-ingest-inbox-v1", "cursor": "news-ingest:" + x.kind + ":daily:-123:42:created:aaaaaaaaaaaaaaaa"}
		check := func(id, poll string) bool { return inboxPage(r, p, link, id, poll, digest) }
		poll := "inbox:45:" + digest
		if !check("42", "aaaaaaaa-aaaa-8aaa-aaaa-aaaaaaaaaaaa") || check("42", "baaaaaaa-aaaa-8aaa-aaaa-aaaaaaaaaaaa") {
			t.Fatal("lease must match the capture", x.kind)
		}
		if !check("42", poll) || check("43", poll) || check("42", poll+"a") {
			t.Fatal(x.kind)
		}
		for field, bad := range (obj{"url": link + "x", "completeness": "partial", "cursor": "different", "published_at": "unknown"}) {
			old := p[field]
			p[field] = bad
			if check("42", poll) {
				t.Fatal(field)
			}
			p[field] = old
		}
	}
}

func TestInboxBinding(t *testing.T) {
	for _, tc := range []struct{ platform, origin, post string }{
		{"telegram", "https://t.me", "42"}, {"max", "https://max.ru", "ABC_1"},
	} {
		endpoint := tc.origin + "/daily"
		policy := obj{"origin": tc.origin, "path_prefixes": []any{"/daily/"}}
		n := obj{"type": tc.platform, "endpoint": endpoint, "external_chat_id": "-123", "article_url_policy": policy, "rights": obj{"verified": true, "allow_storage": true}}
		r := obj{"kind": tc.platform, "url": endpoint, "external_chat_id": "-123", "enabled": false, "article_url_policy": policy}
		if channelBinding(obj{"type": "rss"}, r) {
			t.Fatal("RSS impersonates reader")
		}
		if !supportedSource(n) || !channelBinding(n, r) || !requiresFacts(n) || !articleAllowed(n, endpoint+"/"+tc.post) {
			t.Fatal(tc.platform)
		}
		if articleAllowed(n, endpoint+"/other/"+tc.post) || articleAllowed(n, endpoint+"/"+tc.post+"?x=1") {
			t.Fatal("wrong post")
		}
		r["external_chat_id"] = "-124"
		if channelBinding(n, r) {
			t.Fatal("wrong chat")
		}
		for _, v := range []string{"", "0", "01", "9223372036854775808"} {
			n["external_chat_id"] = v
			r["external_chat_id"] = v
			if supportedSource(n) || channelBinding(n, r) {
				t.Fatal("invalid id")
			}
		}
	}
}
