package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"testing"
)

func checkDigest(t *testing.T, ctx context.Context, db *sql.DB) {
	_, err := db.ExecContext(ctx, `CREATE TABLE editorial_news.source_poll_events(instance_id text,source_id text,created_at timestamptz,error_code text);
 CREATE TABLE editorial_news.observations(instance_id text,source_id text,event_id text,observation_id text,canonical_url text,title text,published_at double precision,updated_at double precision,received_at timestamptz,decision text,gate_requested_use text,gate_accepted boolean,gate_reason_codes jsonb);
 INSERT INTO editorial_news.observations
 SELECT 'digest',src,ev,id,'https://example.org','test',floor(extract(epoch from now()))-age-0.25,null,to_timestamp(1),'new_event','summary',ok,reason::jsonb
 FROM (VALUES ('aa','a','older',100,true,'[]'),('aa','a','latest',50,true,'[]'),
 ('aa','b','unknown',10,true,'[]'),('aa','c','expired',8000,true,'[]'),
 ('bb','d','terms',12,true,'[]'),('cc','e','rights',5,true,'[]'),
 ('aa','f','language',1,false,'["NEWS_RU_TITLE_LANGUAGE_UNCERTAIN"]'),
 ('aa','g','mixed',2,false,'["NEWS_RU_TITLE_LANGUAGE_UNCERTAIN","GEOGRAPHY"]'))v(src,ev,id,age,ok,reason);
 ALTER TABLE editorial_news.observations ADD external_id text DEFAULT 'article',ADD body text DEFAULT 'Текст новости';
 INSERT INTO editorial_news.source_poll_events VALUES('digest','bb',to_timestamp(2),'SOURCE_LICENSE_URL_CHANGED');
 INSERT INTO editorial_news.prepare_claims(instance_id,observation_id,state) VALUES('digest','unknown','blocked_unknown')`)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if _, err := db.ExecContext(ctx, "DELETE FROM editorial_news.prepare_claims WHERE instance_id='digest' AND observation_id='unknown'"); err != nil {
			t.Error(err)
		}
	})
	var cfg obj
	if err = json.Unmarshal([]byte(`{"instance_id":"digest","profile":"news","pipeline":{"translation":"none"},"topics":{"languages":["ru"]},"freshness":{"max_publish_age_seconds":7200},"sources":[{"source_id":"aa","rights":{"status":"verified","allowed_uses":["summary"]}},{"source_id":"bb","rights":{"status":"verified","allowed_uses":["summary"]}},{"source_id":"cc","rights":{"status":"pending","allowed_uses":["summary"]}}]}`), &cfg); err != nil {
		t.Fatal(err)
	}
	for _, c := range []struct {
		skip, pin string
		n         int
	}{{"", "", 2}, {"", "older", 0}, {"", "latest", 1}, {"aa", "", 0}, {"", "unknown", 0}} {
		r, e := ReadDiagnosticDigest(ctx, db, cfg, c.skip, c.pin)
		if e != nil || len(r) != c.n || c.n > 0 && r[0].Observation != "latest" || c.n == 2 && (!r[1].Recheck || r[1].Observation != "language") {
			t.Fatalf("%+v %v %v", c, r, e)
		}
	}
	if _, e := ReadDiagnosticDigest(ctx, db, cfg, "unknown", ""); e != ErrScope {
		t.Fatal(e)
	}
	t.Run("source_input", func(t *testing.T) { checkSourceInput(t, ctx, db, cfg) })
}
