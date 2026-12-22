package prepare

import "testing"

func TestArticleAndTextKey(t *testing.T) {
	if textKey("  НОВОСТЬ\nо  Петербурге ") != "0fafc4994f7a013f180e5d6898c8b508ceac1974108b0e0a776392f76d51686f" {
		t.Fatal("Python fingerprint mismatch")
	}
	n := obj{"article_url_policy": obj{"origin": "https://example.invalid", "path_prefixes": []any{"/news/"}}}
	if !articleAllowed(n, "https://example.invalid/news/1") {
		t.Fatal("section")
	}
	for _, path := range []string{"https://example.invalid/newspaper", "https://example.invalid/news/../private", "https://example.invalid/news/%252e", "https://other.invalid/news/1", "https://user@example.invalid/news/1", "http://example.invalid/news/1"} {
		if articleAllowed(n, path) {
			t.Fatal(path)
		}
	}
}
