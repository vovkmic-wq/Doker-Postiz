package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"math"
	"reflect"
	"regexp"
	"slices"
	"time"
)

// SourceInput binds the candidate to its poll. It carries no authority to run a model.
type SourceInput struct {
	Item                        Material
	PollID, StateHash, TermsRaw string
	RawHashes                   []string
}

var receiptPart = regexp.MustCompile("^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")

const sourceInputSQL = `WITH eligible AS (` + digestSQL + `)
 SELECT o.external_id,o.body,o.published_at,o.received_at,p.poll_id,p.state_hash,p.outcome
 FROM eligible e JOIN editorial_news.observations o ON o.observation_id=e.observation_id AND o.instance_id=$1
 JOIN editorial_news.source_poll_events p ON p.instance_id=o.instance_id AND p.source_id=o.source_id AND p.created_at=o.received_at
 WHERE o.source_id=$9 AND o.decision='new_event' AND o.event_id=$5 AND o.canonical_url=$6 AND o.title=$7 AND e.recheck_title=$8
 AND NOT EXISTS (SELECT FROM editorial_news.observations l WHERE l.instance_id=o.instance_id AND l.event_id=o.event_id
 AND l.received_at>=o.received_at AND l.decision IN ('possible_update','conflict_review'))
 AND CASE WHEN $10::text='' THEN NOT EXISTS (
    SELECT FROM editorial_news.prepare_claims c WHERE c.instance_id=o.instance_id AND c.observation_id=o.observation_id)
 ELSE EXISTS (SELECT FROM editorial_news.prepare_claims c WHERE c.instance_id=o.instance_id AND c.observation_id=o.observation_id
    AND c.claim_id::text=$10 AND c.profile_revision=$11 AND c.evidence_sha256=$12 AND c.state=$13
    AND c.state IN ('claimed','bound','model_started')) END
 LIMIT 2`

func ReadSourceInput(ctx context.Context, db *sql.DB, b RegistryBinding, d DigestEntry, exclusions string) (SourceInput, error) {
	return readSourceInput(ctx, db, b, d, exclusions, "", "", "")
}

func readSourceInput(ctx context.Context, db *sql.DB, b RegistryBinding, d DigestEntry, exclusions, id, evidence, state string) (SourceInput, error) {
	var zero, v SourceInput
	r := asMap(b.SourceConfig["rights"])
	var age int64
	encoded, _ := json.Marshal(asMap(b.Config["freshness"])["max_publish_age_seconds"])
	if d.Source != b.Source || b.SourceConfig["source_id"] != b.Source || b.Endpoint == "" || d.Decision != "new_event" || d.Observation == "" || json.Unmarshal(encoded, &age) != nil || age <= 0 || r["status"] != "verified" || !slices.Contains(ids(r["allowed_uses"]), "summary") {
		return zero, ErrScope
	}
	sources, err := digestSources(b.Config, exclusions)
	if err != nil || !slices.Contains(sources, d.Source) || b.Config["instance_id"] != b.Instance {
		return zero, ErrScope
	}
	tx, err := db.BeginTx(ctx, &sql.TxOptions{ReadOnly: true, Isolation: sql.LevelRepeatableRead})
	if err != nil {
		return zero, err
	}
	defer tx.Rollback()
	rows, err := tx.QueryContext(ctx, sourceInputSQL, b.Instance, sources, d.Observation, age, d.Event, d.URL, d.Title, d.Recheck, d.Source, id, b.Revision, evidence, state)
	if err != nil {
		return zero, err
	}
	defer rows.Close()
	var pub float64
	var received time.Time
	var outcome string
	if !rows.Next() {
		if rows.Err() != nil {
			return zero, rows.Err()
		}
		return zero, ErrScope
	}
	if err = rows.Scan(&v.Item.ID, &v.Item.Text, &pub, &received, &v.PollID, &v.StateHash, &outcome); err != nil {
		return zero, err
	}
	if rows.Next() || outcome != "success" || !hash.MatchString(v.StateHash) || v.PollID == "" || pub <= 0 || math.IsNaN(pub) || math.IsInf(pub, 0) {
		return zero, ErrScope
	}
	if rows.Err() != nil {
		return zero, rows.Err()
	}
	seconds, fraction := math.Modf(pub)
	v.Item.Published = time.Unix(int64(seconds), int64(math.Round(fraction*1e9))).UTC()
	if kind := str(b.SourceConfig["kind"]); inboxType(kind) {
		var ok bool
		v.Item.Published, ok = inboxPublished(kind, pub)
		if !ok {
			return zero, ErrScope
		}
	}
	v.Item.Title = d.Title
	v.Item.URL = d.URL
	var channel publicChannel
	if b.SourceConfig["kind"] == "html" {
		var ok bool
		channel, ok = channelScope(b.Endpoint, str(asMap(b.SourceConfig["collector"])["extraction_profile"]), asMap(b.SourceConfig["article_url_policy"]))
		id, valid := channel.post(d.URL)
		if !ok || !valid || id != v.Item.ID {
			return zero, ErrScope
		}
	}
	pages, err := tx.QueryContext(ctx, `SELECT observation_hash,raw_sha256,observation,raw_asset_id,raw_size_bytes,raw_asset_revision,raw_receipt_id
 FROM editorial_news.source_observations WHERE instance_id=$1 AND source_id=$2 AND created_at=$3 ORDER BY observation_hash LIMIT 21`, b.Instance, b.Source, received)
	if err != nil {
		return zero, err
	}
	defer pages.Close()
	license := str(r["license_url"])
	format := str(r["license_terms_format"])
	if format == "mchs-regional-cc-by-v1" && !regexp.MustCompile("^"+regexp.QuoteMeta(license)+"/[0-9]+/?$").MatchString(d.URL) {
		return zero, ErrScope
	}
	var expected []string
	for _, h := range ids(r["evidence_hashes"]) {
		if !hash.MatchString(h) {
			return zero, ErrScope
		}
		expected = append(expected, "sha256:"+h)
	}
	slices.Sort(expected)
	found := false
	channelPages := map[string]bool{}
	for n := 1; pages.Next(); n++ {
		var stored, raw string
		var data []byte
		var page obj
		var asset, receipt sql.NullString
		var size, rev sql.NullInt64
		if err = pages.Scan(&stored, &raw, &data, &asset, &size, &rev, &receipt); err != nil {
			return zero, err
		}
		if n > 20 || len(expected) == 0 || !hash.MatchString(raw) || json.Unmarshal(data, &page) != nil || !validSourcePage(page, b.Instance, d.Source, stored) || page["raw_hash"] != "sha256:"+raw {
			return zero, ErrScope
		}
		rights := asMap(page["rights"])
		got := ids(rights["evidence_hashes"])
		slices.Sort(got)
		if rights["status"] != "verified" || str(r["basis"]) == "" || rights["basis"] != r["basis"] || rights["license_url"] != r["license_url"] || !slices.Equal(expected, got) {
			return zero, ErrScope
		}
		if inboxType(b.SourceConfig["kind"]) {
			if n != 1 || !inboxPage(b.SourceConfig, page, d.URL, v.Item.ID, v.PollID, stored) ||
				!receiptPart.MatchString(asset.String) || !receiptPart.MatchString(receipt.String) ||
				size.Int64 < 1 || rev.Int64 < 1 {
				return zero, ErrScope
			}
			t, err := time.Parse(time.RFC3339Nano, str(page["published_at"]))
			if err != nil || t.UnixMicro() != v.Item.Published.UnixMicro() {
				return zero, ErrScope
			}
			found = true
			v.RawHashes = append(v.RawHashes, raw)
		} else if license != "" && page["url"] == license {
			if v.TermsRaw != "" {
				return zero, ErrScope
			}
			if format == "" {
				if raw != r["license_terms_sha256"] {
					return zero, ErrScope
				}
			} else if !receiptPart.MatchString(asset.String) || !receiptPart.MatchString(receipt.String) || size.Int64 < 1 || rev.Int64 < 1 || !reflect.DeepEqual(page["license_terms"], obj{"format": format, "sha256": r["license_terms_sha256"]}) {
				return zero, ErrScope
			}
			v.TermsRaw = raw
		} else {
			if channel.platform != "" {
				if page["parser_version"] != "max-postiz-agent-0.15.28."+channel.platform+"_public_v1" || !receiptPart.MatchString(asset.String) || !receiptPart.MatchString(receipt.String) || size.Int64 < 1 || rev.Int64 < 1 {
					return zero, ErrScope
				}
				link := str(page["url"])
				if channelPages[link] {
					return zero, ErrScope
				}
				channelPages[link] = true
			}
			v.RawHashes = append(v.RawHashes, raw)
			found = found || page["url"] == b.Endpoint
		}
	}
	if pages.Err() != nil {
		return zero, pages.Err()
	}
	if !found || license != "" && v.TermsRaw == "" || channel.platform != "" && !channel.validPages(channelPages, b.Endpoint, d.URL) {
		return zero, ErrScope
	}
	if err = tx.Commit(); err != nil {
		return zero, err
	}
	return v, nil
}
