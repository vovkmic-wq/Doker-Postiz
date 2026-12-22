package prepare

import (
	"bytes"
	"encoding/json"
	"io"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"unicode/utf8"
)

type NativeSettings struct {
	Channel    obj
	Sources    map[string]obj
	ConfigID   string
	WindowDays int
}

func settingsObject(raw []byte, kind string) obj {
	raw = bytes.TrimPrefix(raw, []byte{0xef, 0xbb, 0xbf})
	d := json.NewDecoder(bytes.NewReader(raw))
	d.UseNumber()
	allow := func(path []string) bool {
		switch kind {
		case "app":
			return slices.Equal(path, []string{".notifications", ".destination_ref"}) || slices.Equal(path, []string{".video", ".workflow_sha256"})
		case "sources":
			return len(path) == 3 && path[0] == ".sources" && path[1] == "" && slices.Contains([]string{".access_ref", ".external_chat_id", ".extraction_profile"}, path[2])
		}
		return false
	}
	if !utf8.Valid(raw) || !walkWithNulls(d, 0, []string{}, allow) {
		return nil
	}
	if _, err := d.Token(); err != io.EOF {
		return nil
	}
	d = json.NewDecoder(bytes.NewReader(raw))
	d.UseNumber()
	var v obj
	if d.Decode(&v) != nil {
		return nil
	}
	return v
}

var topicBlock = regexp.MustCompile("(?s)<!-- TOPIC_CONFIG_BEGIN -->\\s*```json\\s*(.*?)\\s*```\\s*<!-- TOPIC_CONFIG_END -->")

// Inputs must come from the schema-validated deployment. Pin the app separately:
// Settings.hash covers only topic, sources and browser publication configuration.
func DecodeSettings(app, topic, sources []byte, appPin, configPin string) (NativeSettings, error) {
	var zero NativeSettings
	if !hash.MatchString(configPin) || sha(app) != appPin || len(app) > 1<<20 || len(topic) > 1<<20 || len(sources) > 16<<20 || bytes.Count(topic, []byte("<!-- TOPIC_CONFIG_BEGIN -->")) != 1 {
		return zero, ErrScope
	}
	block := topicBlock.FindSubmatch(topic)
	if len(block) != 2 {
		return zero, ErrScope
	}
	a := settingsObject(app, "app")
	p := settingsObject(block[1], "topic")
	s := settingsObject(sources, "sources")
	maxCfg := asMap(a["max"])
	if a["topic_path"] != "TOPIC.md" || a["sources_path"] != "config/sources.json" || maxCfg["adapter_mode"] != "browser" || len(list(p["channels"])) != 1 || len(list(s["sources"])) == 0 {
		return zero, ErrScope
	}
	fingerprint := sha(hubSpacing(canon(obj{"topic": p, "sources": s, "publisher": maxCfg})))
	if fingerprint != configPin {
		return zero, ErrScope
	}
	days, ok := asMap(a["deduplication"])["semantic_window_days"].(json.Number)
	window, err := strconv.Atoi(string(days))
	if !ok || err != nil || window < 1 || window > 36500 {
		return zero, ErrScope
	}
	var ch obj
	if json.Unmarshal(canon(list(p["channels"])[0]), &ch) != nil || ch["id"] != "main" || ch["enabled"] != true || ch["output_language"] != "ru" || asMap(ch["publication"])["mode"] != "review" {
		return zero, ErrScope
	}
	result := NativeSettings{ch, map[string]obj{}, fingerprint, window}
	for _, v := range list(s["sources"]) {
		n := asMap(v)
		id := str(n["id"])
		rights := asMap(n["rights"])
		if !digestSourceID.MatchString(id) || result.Sources[id] != nil || n["purpose"] != "news" || !supportedSource(n) || !strings.HasPrefix(strings.ToLower(str(n["language_hint"])), "ru") || !slices.Equal(ids(n["channel_ids"]), []string{"main"}) {
			return zero, ErrScope
		}
		result.Sources[id] = n
		if n["enabled"] == true && (rights["verified"] != true || rights["allow_storage"] != true) {
			return zero, ErrScope
		}
	}
	return result, nil
}
