package prepare

import (
	"encoding/json"
	"io"
	"os"
	"strings"
	"testing"
)

func TestSourceContract(t *testing.T) {
	p := obj{"contract": "SourceObservation/v1", "instance_id": "digest", "source_id": "aa", "url": "https://example.org/rss", "parser_version": "rss-v1", "cursor": "лист&<>\u2028\\u2028\u2029", "completeness": "complete", "raw_hash": "sha256:" + strings.Repeat("c", 64), "fetched_at": "2026-12-19T13:00:00Z", "rights": obj{"basis": "permit", "status": "verified", "evidence_hashes": []any{"sha256:" + strings.Repeat("a", 64)}}}
	const pythonHash = "01a48afc655ab22e4f1311ddbf11c4ee888ddf80fdcfd8e755bd74263dd8a8c9"
	check := func(h string) bool { return validSourcePage(p, "digest", "aa", h) }
	if !check(pythonHash) || check(strings.Repeat("0", 64)) {
		t.Fatal(sourceHash(p))
	}
	for key, v := range (obj{"instance_id": "other", "source_id": "other", "contract": "old", "parser_version": "!", "cursor": 12, "updated_at": nil, "fetched_at": "2026-12-19T13:00:00+00:00", "url": "https://user@example.org", "extra": true, "completeness": "partial"}) {
		old, ok := p[key]
		p[key] = v
		if check(sourceHash(p)) {
			t.Error(key)
		}
		if ok {
			p[key] = old
		} else {
			delete(p, key)
		}
	}
	p["url"] = "https://47news.ru/pages/14/"
	asMap(p["rights"])["license_url"] = p["url"]
	p["license_terms"] = obj{"format": "47news-terms-html-v1", "sha256": strings.Repeat("a", 64)}
	if !check(sourceHash(p)) {
		t.Fatal("valid terms")
	}
	asMap(p["license_terms"])["format"] = "pro-volhov-terms-html-v1"
	if check(sourceHash(p)) {
		t.Fatal("wrong endpoint")
	}
}

// A one-way stream of envelopes only. No database or model credentials.
func TestSourceStream(t *testing.T) {
	if os.Getenv("NEWS_GO_SOURCE_STREAM") != "1" {
		t.Skip("requires isolated read-only stream")
	}
	d := json.NewDecoder(os.Stdin)
	n := 0
	for {
		var row struct {
			Instance, Source, Stored, Raw string
			Page                          obj
		}
		err := d.Decode(&row)
		if err == io.EOF {
			break
		}
		if err != nil || !hash.MatchString(row.Raw) || row.Page["raw_hash"] != "sha256:"+row.Raw || !validSourcePage(row.Page, row.Instance, row.Source, row.Stored) {
			t.Fatalf("invalid envelope %d", n)
		}
		n++
	}
	if n == 0 {
		t.Fatal("empty stream")
	}
	t.Logf("verified=%d", n)
}
