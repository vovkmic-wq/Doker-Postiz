package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"regexp"
	"slices"
	"strings"
	"unicode/utf8"
)

var planSourceID = regexp.MustCompile("^[a-z][a-z0-9-]{1,47}$")
var planCommand = regexp.MustCompile("(?i)^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
var planHash = regexp.MustCompile("^[0-9a-f]{64}$")
var planSeparator = regexp.MustCompile(`\\(?:\\|u2028|u2029)`)

func planJSON(v any) []byte {
	var b bytes.Buffer
	enc := json.NewEncoder(&b)
	enc.SetEscapeHTML(false)
	if enc.Encode(v) != nil {
		return nil
	}
	// Python ensure_ascii=False keeps the Unicode separators as literal UTF-8.
	raw := bytes.TrimSuffix(b.Bytes(), []byte("\n"))
	return planSeparator.ReplaceAllFunc(raw, func(m []byte) []byte {
		if len(m) == 2 {
			return m
		}
		if m[5] == '8' {
			return []byte("\u2028")
		}
		return []byte("\u2029")
	})
}

func planDigest(v any) string      { return fmt.Sprintf("%x", sha256.Sum256(planJSON(v))) }
func planMap(v any) map[string]any { m, _ := v.(map[string]any); return m }

var chatID = regexp.MustCompile("^-?[1-9][0-9]{0,18}$")

func planRights(source map[string]any) error {
	messenger := source["kind"] == "telegram" || source["kind"] == "max"
	if source["kind"] != "rss" && !messenger {
		return errors.New("ACTIVATION_SOURCE_REQUIRES_DEDICATED_IMPORTER")
	}
	rights := planMap(source["rights"])
	evidence, _ := rights["evidence_hashes"].([]any)
	unverified := errors.New("ACTIVATION_SOURCE_RIGHTS_UNVERIFIED")
	if rights["status"] != "verified" || len(evidence) == 0 {
		return unverified
	}
	hashes := map[string]bool{}
	for _, v := range evidence {
		h, _ := v.(string)
		if !planHash.MatchString(h) || hashes[h] {
			return unverified
		}
		hashes[h] = true
	}
	// Maintenance restores only the existing pinned fetch plan. This does
	// not grant AI processing or publication rights to a reader.
	if messenger {
		reader := planMap(source["inbox_reader"])
		id, _ := source["external_chat_id"].(string)
		evidence, _ := reader["evidence_hash"].(string)
		if !chatID.MatchString(id) || reader["contract"] != "news-ingest-v1" ||
			reader["automatic_read"] != true || reader["storage"] != true || !hashes[evidence] {
			return errors.New("ACTIVATION_SOURCE_REQUIRES_DEDICATED_IMPORTER")
		}
	}
	if license, ok := rights["license_terms_sha256"]; ok {
		h, _ := license.(string)
		if !hashes[h] {
			return unverified
		}
	}
	uses, _ := rights["allowed_uses"].([]any)
	text := false
	for _, u := range uses {
		if _, ok := u.(string); !ok {
			return unverified
		}
		if u == "summary" || u == "full_translation" || u == "full_repost" {
			text = true
		}
	}
	if !text {
		return errors.New("ACTIVATION_SOURCE_TEXT_USE_NOT_ALLOWED")
	}
	if planMap(source["article_url_policy"]) == nil {
		return errors.New("ACTIVATION_SOURCE_URL_POLICY_REQUIRED")
	}
	return nil
}

// Input comes from a validated, independently pinned JSONB profile. Recheck
// the VM113 scope and selected RSS permissions before compiling either state.
func compilePlan(config []byte, revision, command, who, state string, ids []string) ([]byte, string, error) {
	fail := func(code string) ([]byte, string, error) { return nil, "", errors.New(code) }
	var profile map[string]any
	dec := json.NewDecoder(bytes.NewReader(config))
	dec.UseNumber()
	if !utf8.Valid(config) || dec.Decode(&profile) != nil || dec.Decode(new(any)) != io.EOF {
		return fail("ACTIVATION_PROFILE_INVALID")
	}
	if revision != "sha256:"+planDigest(profile) {
		return fail("ACTIVATION_PROFILE_REVISION_CONFLICT")
	}
	targets, _ := planMap(profile["publication"])["targets"].([]any)
	approval := planMap(profile["approval"])
	sources, _ := profile["sources"].([]any)
	if profile["instance_id"] != instance || profile["profile"] != "news" || profile["schema_version"] != json.Number("1") || profile["state"] != "paused" || len(approval) != 1 || approval["mode"] != "manual" || targets == nil || len(targets) != 0 || sources == nil {
		return fail("ACTIVATION_PROFILE_INVALID")
	}
	if !planCommand.MatchString(command) {
		return fail("ACTIVATION_COMMAND_ID_INVALID")
	}
	if !utf8.ValidString(who) || strings.TrimSpace(who) == "" || utf8.RuneCountInString(who) > 128 {
		return fail("ACTIVATION_ACTOR_INVALID")
	}
	if state != "paused" && state != "polling" {
		return fail("ACTIVATION_STATE_INVALID")
	}
	if len(ids) > 100 {
		return fail("ACTIVATION_SOURCES_INVALID")
	}
	order := slices.Clone(ids)
	slices.Sort(order)
	for i, id := range order {
		if !planSourceID.MatchString(id) {
			return fail("ACTIVATION_SOURCES_INVALID")
		}
		if i > 0 && order[i-1] == id {
			return fail("ACTIVATION_SOURCES_DUPLICATED")
		}
	}
	if state == "paused" && len(order) != 0 {
		return fail("PAUSED_ACTIVATION_HAS_SOURCES")
	}
	if state == "polling" && len(order) == 0 {
		return fail("POLLING_ACTIVATION_EMPTY")
	}
	byID := map[string]map[string]any{}
	for _, row := range sources {
		s := planMap(row)
		id, _ := s["source_id"].(string)
		if !planSourceID.MatchString(id) || byID[id] != nil || s["enabled"] != false {
			return fail("ACTIVATION_PROFILE_INVALID")
		}
		byID[id] = s
	}
	selected := []map[string]string{}
	for _, id := range order {
		s := byID[id]
		if s == nil {
			return fail("ACTIVATION_SOURCE_UNKNOWN")
		}
		if err := planRights(s); err != nil {
			return nil, "", err
		}
		selected = append(selected, map[string]string{"source_id": id, "source_config_sha256": planDigest(s)})
	}
	caps := []string{}
	if state == "polling" {
		caps = append(caps, "fetch_sources")
	}
	plan := map[string]any{"schema": "SourcePollActivationPlan/v1", "command_id": strings.ToLower(command), "actor": strings.TrimSpace(who), "instance_id": instance, "profile_revision": revision, "state": state, "sources": selected, "capabilities": caps}
	hash := planDigest(plan)
	plan["plan_sha256"] = hash
	return planJSON(plan), hash, nil
}
