package prepare

import (
	"context"
	"database/sql"
	"strings"
	"testing"
)

func checkSourceInput(t *testing.T, ctx context.Context, db *sql.DB, cfg obj) {
	run := func(q string) {
		t.Helper()
		if _, err := db.ExecContext(ctx, q); err != nil {
			t.Fatal(err)
		}
	}
	run(`ALTER TABLE editorial_news.observations ADD external_id text DEFAULT 'article',ADD body text DEFAULT 'Текст новости';
 ALTER TABLE editorial_news.source_poll_events ADD poll_id text DEFAULT 'poll', ADD outcome text DEFAULT 'success',ADD state_hash text DEFAULT repeat('b',64);
 INSERT INTO editorial_news.source_poll_events(instance_id,source_id,created_at) VALUES('digest','aa',to_timestamp(1));
 CREATE TABLE editorial_news.source_observations(instance_id text,source_id text,created_at timestamptz,observation_hash text,raw_sha256 text,observation jsonb,raw_asset_id text,raw_size_bytes bigint,raw_asset_revision bigint,raw_receipt_id text);
 INSERT INTO editorial_news.source_observations VALUES('digest','aa',to_timestamp(1),'68f0aa2b743cc43c34b233dfd88aa232d82fe8d548299810124c5bb1273f5d3d',repeat('c',64),'{"completeness":"complete","contract":"SourceObservation/v1","cursor":null,"fetched_at":"2026-12-19T13:00:00Z","instance_id":"digest","parser_version":"rss-v1","raw_hash":"sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc","rights":{"basis":"permit","evidence_hashes":["sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"],"status":"verified"},"source_id":"aa","url":"https://example.org/rss"}')`)
	r, err := ReadDiagnosticDigest(ctx, db, cfg, "", "latest")
	if err != nil || len(r) != 1 {
		t.Fatal(err)
	}
	b := RegistryBinding{Instance: "digest", Source: "aa", Config: cfg, Endpoint: "https://example.org/rss", SourceConfig: asMap(list(cfg["sources"])[0])}
	rights := asMap(b.SourceConfig["rights"])
	rights["basis"] = "permit"
	rights["evidence_hashes"] = []any{strings.Repeat("a", 64)}
	v, err := ReadSourceInput(ctx, db, b, r[0], "")
	if err != nil || v.Item.Text != "Текст новости" || v.Item.Published.Nanosecond() != 750000000 || v.PollID != "poll" || len(v.RawHashes) != 1 {
		t.Fatal(v, err)
	}
	if _, e := ReadSourceInput(ctx, db, b, r[0], "aa"); e != ErrScope {
		t.Fatal("excluded source", e)
	}
	reject := func() {
		t.Helper()
		if _, e := ReadSourceInput(ctx, db, b, r[0], ""); e != ErrScope {
			t.Fatal("expected scope rejection", e)
		}
	}
	run("UPDATE editorial_news.source_observations SET raw_sha256=repeat('d',64)")
	reject()
	run("UPDATE editorial_news.source_observations SET raw_sha256=repeat('c',64);UPDATE editorial_news.observations SET decision='conflict_review' WHERE observation_id='older'")
	reject()
	run("UPDATE editorial_news.observations SET decision='new_event';INSERT INTO editorial_news.source_poll_events(instance_id,source_id,created_at,poll_id) VALUES('digest','aa',to_timestamp(1),'another')")
	reject()
}
