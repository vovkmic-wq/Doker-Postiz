package prepare

import (
	"regexp"
	"strings"
)

var channelEndpoint = regexp.MustCompile(`^https://(t\.me/s|max\.ru)/([A-Za-z0-9_]{3,64})$`)
var telegramPostID = regexp.MustCompile(`^[1-9][0-9]{0,18}$`)
var maxPostID = regexp.MustCompile(`^[A-Za-z0-9_-]{5,128}$`)

type publicChannel struct{ platform, handle, prefix string }

func channelScope(endpoint, profile string, policy obj) (publicChannel, bool) {
	parts := channelEndpoint.FindStringSubmatch(endpoint)
	if parts == nil {
		return publicChannel{}, false
	}
	name, origin := "telegram", "https://t.me"
	if parts[1] == "max.ru" {
		name, origin = "max", "https://max.ru"
	}
	paths := ids(policy["path_prefixes"])
	path := "/" + parts[2] + "/"
	if profile != name+"_public_v1" || len(policy) != 2 || policy["origin"] != origin || len(paths) != 1 || paths[0] != path {
		return publicChannel{}, false
	}
	return publicChannel{name, parts[2], origin + path}, true
}

func (c publicChannel) post(link string) (string, bool) {
	id, ok := strings.CutPrefix(link, c.prefix)
	if !ok || !(c.platform == "telegram" && telegramPostID.MatchString(id) || c.platform == "max" && maxPostID.MatchString(id)) {
		return "", false
	}
	return c.platform + ":" + c.handle + ":" + id, true
}

func nativeChannel(n obj) (publicChannel, bool) {
	return channelScope(str(n["endpoint"]), str(n["extraction_profile"]), asMap(n["article_url_policy"]))
}

func supportedSource(n obj) bool {
	if inboxType(n["type"]) {
		_, ok := inboxScope(n)
		return ok
	}
	if n["type"] == "rss" {
		return n["extraction_profile"] != "telegram_public_v1" && n["extraction_profile"] != "max_public_v1"
	}
	_, ok := nativeChannel(n)
	return n["type"] == "html" && ok
}

// Telegram previews contain the post itself. MAX additionally needs the
// matching detail receipt, even when other posts from this poll are present.
func (c publicChannel) validPages(pages map[string]bool, endpoint, post string) bool {
	if !pages[endpoint] {
		return false
	}
	if c.platform == "telegram" {
		return len(pages) == 1
	}
	if c.platform != "max" || !pages[post] {
		return false
	}
	for link := range pages {
		if _, ok := c.post(link); link != endpoint && !ok {
			return false
		}
	}
	return true
}

func channelBinding(n, r obj) bool {
	if inboxType(n["type"]) || inboxType(r["kind"]) {
		c, ok := inboxScope(n)
		rights := asMap(n["rights"])
		return ok && r["kind"] == c.platform && r["enabled"] == false &&
			r["url"] == n["endpoint"] && r["external_chat_id"] == n["external_chat_id"] &&
			rights["verified"] == true && rights["allow_storage"] == true &&
			inboxPolicy(c, asMap(r["article_url_policy"]))
	}
	if n["type"] != "html" && r["kind"] != "html" {
		return true
	}
	rights := asMap(n["rights"])
	if n["type"] != "html" || r["kind"] != "html" || r["enabled"] != false || rights["verified"] != true || rights["allow_storage"] != true {
		return false
	}
	collector := asMap(r["collector"])
	limit, ok := collector["max_items_per_run"].(float64)
	if !ok || limit < 1 || limit > 100 || float64(int(limit)) != limit {
		return false
	}
	nc, ok := nativeChannel(n)
	rc, valid := channelScope(str(r["url"]), str(collector["extraction_profile"]), asMap(r["article_url_policy"]))
	return ok && valid && nc == rc
}
