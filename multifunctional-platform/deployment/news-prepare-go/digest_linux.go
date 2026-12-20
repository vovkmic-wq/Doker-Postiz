package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"regexp"
	"slices"
	"strings"
)

// V18 diagnostic input mode. Keep selection aligned with news_store.read_event_digest.
// Digest entries alone never authorize a claim, generation or publication.
const digestSQL = `SELECT * FROM (SELECT DISTINCT ON (event_id) event_id, observation_id, source_id, canonical_url, title, COALESCE(updated_at,published_at) AS event_time, decision, NOT gate_accepted AS recheck_title FROM editorial_news.observations AS o WHERE instance_id=$1
 AND source_id=ANY($2::text[])
 AND NOT (o.decision='older_revision_seen' AND o.gate_accepted AND EXISTS (
   SELECT FROM editorial_news.observations base
   WHERE base.instance_id=o.instance_id AND base.event_id=o.event_id
    AND base.source_id=o.source_id AND base.external_id=o.external_id
    AND base.canonical_url=o.canonical_url AND base.title=o.title
    AND base.published_at=o.published_at AND base.updated_at IS NOT DISTINCT FROM o.updated_at
    AND base.received_at<o.received_at AND base.decision='new_event'
    AND base.gate_accepted AND base.gate_requested_use='summary'
    AND base.body<>o.body
    AND regexp_replace(base.body,'(^|[ ])([Вв] [0-9]+ (жилых |многоквартирных )?дом)ов([ ,.;:!?]|$)','\1\2ах\4')=o.body
    AND NOT EXISTS (SELECT FROM editorial_news.observations other
      WHERE other.instance_id=o.instance_id AND other.event_id=o.event_id
       AND other.observation_id NOT IN (base.observation_id,o.observation_id)
       AND (other.received_at>base.received_at OR (other.received_at=base.received_at
        AND COALESCE(other.updated_at,other.published_at)>=COALESCE(base.updated_at,base.published_at))))))
 AND NOT EXISTS (SELECT 1 FROM editorial_news.source_poll_events AS p WHERE p.instance_id=o.instance_id
 AND p.source_id=o.source_id
 AND p.created_at >= o.received_at
 AND p.error_code IN ('SOURCE_LICENSE_TERMS_CHANGED','SOURCE_LICENSE_URL_CHANGED'))
 AND ($3::text IS NULL OR o.event_id=(SELECT pin.event_id FROM editorial_news.observations pin WHERE pin.instance_id=o.instance_id
 AND pin.observation_id=$3))
 AND event_id IS NOT NULL
 AND (gate_accepted OR (NOT gate_accepted
 AND jsonb_typeof(gate_reason_codes)='array'
 AND gate_reason_codes <> '[]'::jsonb
 AND gate_reason_codes <@ '["LANGUAGE_NOT_ALLOWED_OR_UNKNOWN", "NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED", "NEWS_RU_MATERIAL_TOO_SHORT", "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN", "NEWS_RU_BODY_LANGUAGE_UNCERTAIN", "NEWS_RU_LANGUAGE_TEXT_UNCONFIRMED", "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN", "NEWS_RU_TITLE_NOT_RUSSIAN"]'::jsonb
 AND event_id IS NOT NULL
 AND NOT EXISTS (SELECT 1 FROM editorial_news.observations sibling WHERE sibling.instance_id=o.instance_id
 AND sibling.event_id=o.event_id
 AND sibling.observation_id<>o.observation_id)
 AND decision='new_event'
 AND published_at BETWEEN extract(epoch FROM now()) - $4::bigint
 AND extract(epoch FROM now())))
 AND NOT EXISTS (SELECT 1 FROM editorial_news.prepare_claims claim WHERE claim.instance_id=o.instance_id
 AND claim.observation_id=o.observation_id
 AND claim.state IN ('completed','review_required','duplicate','blocked_unknown'))
 AND gate_requested_use='summary'
 AND COALESCE(updated_at,published_at) BETWEEN extract(epoch FROM now()) - $4::bigint
 AND extract(epoch FROM now()) ORDER BY event_id,event_time DESC,received_at DESC,observation_id) AS recent WHERE ($3::text IS NULL OR observation_id=$3) ORDER BY recheck_title ASC, event_time DESC,event_id LIMIT 20`

type DigestEntry struct {
	Event, Observation, Source, URL, Title string
	EventTime                              float64
	Decision                               string
	Recheck                                bool
}

var digestSourceID = regexp.MustCompile("^[a-z][a-z0-9-]{1,47}$")

func ReadDiagnosticDigest(ctx context.Context, db *sql.DB, cfg obj, exclusions, pin string) ([]DigestEntry, error) {
	instance := str(cfg["instance_id"])
	var age int64
	raw, err := json.Marshal(asMap(cfg["freshness"])["max_publish_age_seconds"])
	if err != nil || json.Unmarshal(raw, &age) != nil || age <= 0 || instance == "" || cfg["profile"] != "news" || asMap(cfg["pipeline"])["translation"] != "none" || !slices.Equal(ids(asMap(cfg["topics"])["languages"]), []string{"ru"}) {
		return nil, ErrScope
	}
	sources, err := digestSources(cfg, exclusions)
	if err != nil {
		return nil, err
	}
	var exact *string
	if pin != "" {
		exact = &pin
	}
	tx, err := db.BeginTx(ctx, &sql.TxOptions{ReadOnly: true})
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	rows, err := tx.QueryContext(ctx, digestSQL, instance, sources, exact, age)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var result []DigestEntry
	for rows.Next() {
		var e DigestEntry
		if err = rows.Scan(&e.Event, &e.Observation, &e.Source, &e.URL, &e.Title, &e.EventTime, &e.Decision, &e.Recheck); err != nil {
			return nil, err
		}
		result = append(result, e)
	}
	if err = rows.Err(); err != nil {
		return nil, err
	}
	if err = tx.Commit(); err != nil {
		return nil, err
	}
	return result, nil
}

func digestSources(cfg obj, exclusions string) ([]string, error) {
	skip := map[string]bool{}
	if exclusions != "" {
		for _, id := range strings.Split(exclusions, ",") {
			if skip[id] || len(skip) >= 100 || !digestSourceID.MatchString(id) {
				return nil, ErrScope
			}
			skip[id] = true
		}
	}
	sources := []string{}
	seen := map[string]bool{}
	for _, v := range list(cfg["sources"]) {
		s := asMap(v)
		id := str(s["source_id"])
		rights := asMap(s["rights"])
		if id == "" || seen[id] {
			return nil, ErrScope
		}
		seen[id] = true
		if skip[id] {
			delete(skip, id)
			continue
		}
		if rights["status"] == "verified" && slices.Contains(ids(rights["allowed_uses"]), "summary") {
			sources = append(sources, id)
		}
	}
	if len(skip) > 0 {
		return nil, ErrScope
	}
	return sources, nil
}
