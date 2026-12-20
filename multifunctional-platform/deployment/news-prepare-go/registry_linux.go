package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"net/url"
	"reflect"
	"slices"
	"strings"
	"time"
	"unicode"
)

var ErrScope = errors.New("NEWS_PREPARE_PROFILE_BINDING_MISMATCH")

// RegistryBinding is immutable for a single poll cycle. Any change between
// selection and committing a result invalidates the original binding.
type RegistryBinding struct {
	Instance, Revision, Source, Endpoint, Plan string
	Activation                                 int64
	Config, SourceConfig                       obj
}

func ReadRegistry(ctx context.Context, db *sql.DB, task Task, source string, native obj) (RegistryBinding, error) {
	var b RegistryBinding
	var cfg, active []byte
	if !revision.MatchString(task.Revision) || source == "" || task.Instance == "" {
		return b, ErrScope
	}
	e := db.QueryRowContext(ctx, `SELECT r.config,i.current_revision,a.activation_revision,a.source_ids,a.plan_sha256
 FROM editorial_control.instances i
 JOIN editorial_control.profile_revisions r ON r.instance_id=i.instance_id AND r.revision=i.current_revision
 JOIN editorial_control.profile_activation_state a ON a.instance_id=i.instance_id AND a.profile_revision=i.current_revision
 WHERE i.instance_id=$1 AND i.current_revision=$2 AND a.state='polling'
 AND NOT EXISTS (SELECT FROM editorial_control.source_poll_pause_requests p WHERE p.instance_id=i.instance_id AND p.state='pending')`, task.Instance, task.Revision).Scan(&cfg, &b.Revision, &b.Activation, &active, &b.Plan)
	if e != nil {
		return b, e
	}
	var sources []string
	if b.Activation < 1 || !hash.MatchString(b.Plan) || json.Unmarshal(active, &sources) != nil || !slices.Contains(sources, source) {
		return RegistryBinding{}, ErrScope
	}
	if json.Unmarshal(cfg, &b.Config) != nil {
		return RegistryBinding{}, ErrScope
	}
	b.Instance, b.Source = task.Instance, source
	if !b.match(task.Channel, native) {
		return RegistryBinding{}, ErrScope
	}
	return b, nil
}
func (b *RegistryBinding) match(channel, native obj) bool {
	p := b.Config
	topics := asMap(p["topics"])
	if p["profile"] != "news" || p["instance_id"] != b.Instance || p["state"] != "paused" || asMap(p["pipeline"])["translation"] != "none" || !slices.Equal(ids(topics["languages"]), []string{"ru"}) || asMap(channel["publication"])["mode"] != "review" || !reflect.DeepEqual(channel["include_topics"], topics["include"]) || !reflect.DeepEqual(channel["exclude_topics"], topics["exclude"]) {
		return false
	}
	b.SourceConfig = nil
	for _, row := range list(p["sources"]) {
		s := asMap(row)
		if s["source_id"] == b.Source {
			if b.SourceConfig != nil {
				return false
			}
			b.SourceConfig = s
		}
	}
	s := b.SourceConfig
	if !channelBinding(native, s) {
		return false
	}
	rights, link := asMap(s["rights"]), asMap(native["rights"])
	b.Endpoint = str(s["url"])
	u, e := url.Parse(b.Endpoint)
	if e != nil || u.Scheme != "https" || u.Hostname() == "" || u.User != nil || u.Fragment != "" || native["id"] != b.Source || native["endpoint"] != b.Endpoint || !slices.Equal(ids(native["channel_ids"]), []string{"main"}) || link["allow_derivative"] != true || rights["status"] != "verified" || !slices.Contains(ids(rights["allowed_uses"]), "summary") {
		return false
	}
	matched := false
	for _, digest := range ids(rights["evidence_hashes"]) {
		if !hash.MatchString(digest) {
			return false
		}
		matched = matched || link["evidence_ref"] == "sha256:"+digest
	}
	return matched
}
func norm(s string) string {
	return strings.Join(strings.FieldsFunc(strings.ToLower(s), func(r rune) bool { return r != '_' && !unicode.IsLetter(r) && !unicode.IsNumber(r) }), " ")
}
func (b RegistryBinding) InScope(m Material, now time.Time) bool {
	f, ok := asMap(b.Config["freshness"])["max_publish_age_seconds"].(float64)
	if !ok || f <= 0 || f > 7200 || m.Published.After(now) || now.Sub(m.Published).Seconds() >= f || m.Title == "" || m.Text == "" {
		return false
	}
	terms := asMap(b.Config["topics"])
	mode := str(asMap(b.Config["profile_options"])["topic_match_mode"])
	if mode == "" {
		mode = "any"
	}
	if mode != "all" && mode != "any" && mode != "any_token" {
		return false
	}
	text := " " + norm(m.Title+" "+m.Text) + " "
	contains := func(term string) bool { return term != "" && strings.Contains(text, " "+term+" ") }
	for _, field := range []string{"include", "exclude", "places", "entities", "authors", "publisher_groups"} {
		if terms[field] == nil && field != "include" && field != "exclude" {
			continue
		}
		values := list(terms[field])
		if values == nil || field == "include" && len(values) == 0 || field == "authors" && len(values) != 0 {
			return false
		}
		matched := 0
		for _, raw := range values {
			key := norm(str(raw))
			if key == "" {
				return false
			}
			yes := contains(key)
			if field == "include" && mode == "any_token" {
				yes = slices.ContainsFunc(strings.Fields(key), contains)
			}
			if field == "publisher_groups" {
				yes = b.SourceConfig["publisher_group"] == raw && str(b.SourceConfig["publisher_group_evidence_hash"]) != ""
			}
			if yes {
				matched++
			}
		}
		if field == "exclude" {
			if matched > 0 {
				return false
			}
			continue
		}
		if len(values) > 0 && matched == 0 || field == "include" && mode == "all" && matched != len(values) {
			return false
		}
	}
	return true
}
