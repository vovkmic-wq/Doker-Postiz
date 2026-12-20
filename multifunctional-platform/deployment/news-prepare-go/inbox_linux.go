package prepare

import (
	"encoding/base64"
	"encoding/binary"
	"encoding/hex"
	"fmt"
	"math"
	"regexp"
	"strconv"
	"strings"
	"time"
)

var inboxRun = regexp.MustCompile("^inbox:[1-9][0-9]{0,18}$")

func inboxPublished(kind string, value float64) (time.Time, bool) {
	// Match messenger_items: Telegram supplies integer seconds and MAX
	// supplies integer milliseconds divided by 1000. Require exact round-trip.
	if !inboxType(kind) || !(value > 0 && value <= 253402300799) {
		return time.Time{}, false
	}
	ms := int64(math.Round(value * 1000))
	if ms <= 0 || float64(ms)/1000 != value || kind == "telegram" && ms%1000 != 0 {
		return time.Time{}, false
	}
	return time.UnixMilli(ms).UTC(), true
}

// Keep historical inbox receipts. New leases require a UUID and bind it to
// the same verified page digest (including the versioned raw capture).
func inboxPollBound(poll, stored string) bool {
	if !hash.MatchString(stored) {
		return false
	}
	if run, bound := strings.CutSuffix(poll, ":"+stored); bound {
		return inboxRun.MatchString(run)
	}
	b, err := hex.DecodeString(stored[:32])
	if err != nil {
		return false
	}
	b[6] = 0x80 | (b[6] & 15)
	b[8] = 0x80 | (b[8] & 63)
	return poll == fmt.Sprintf("%x-%x-%x-%x-%x", b[:4], b[4:6], b[6:8], b[8:10], b[10:])
}

func inboxPage(r, page obj, link, message, poll, stored string) bool {
	kind, id := str(r["kind"]), str(r["external_chat_id"])
	c, ok := inboxScope(obj{"type": kind, "external_chat_id": id, "endpoint": r["url"], "article_url_policy": r["article_url_policy"]})
	if !ok || !inboxPollBound(poll, stored) ||
		page["parser_version"] != "news-ingest-inbox-v1" || page["url"] != link ||
		page["completeness"] != "complete" || !sourceTime(str(page["published_at"])) {
		return false
	}
	if _, valid := c.post(link); !valid {
		return false
	}
	slug := strings.TrimPrefix(link, c.prefix)
	if kind == "telegram" {
		if message != slug {
			return false
		}
	} else {
		data, err := base64.RawURLEncoding.Strict().DecodeString(slug)
		if err != nil || len(data) != 8 || strconv.FormatUint(binary.BigEndian.Uint64(data), 10) != message {
			return false
		}
	}
	prefix := "news-ingest:" + kind + ":" + str(r["source_id"]) + ":" + id + ":" + message + ":"
	tail, ok := strings.CutPrefix(str(page["cursor"]), prefix)
	return ok && inboxVersion.MatchString(tail)
}

var inboxVersion = regexp.MustCompile("^(created|edited):[a-f0-9]{16}$")

var inboxHandle = regexp.MustCompile("^[A-Za-z0-9_]{3,64}$")

func inboxType(v any) bool { return v == "telegram" || v == "max" }

func inboxPolicy(c publicChannel, p obj) bool {
	path := "/" + c.handle + "/"
	paths := ids(p["path_prefixes"])
	return len(p) == 2 && p["origin"] == strings.TrimSuffix(c.prefix, path) && len(paths) == 1 && paths[0] == path
}

func inboxScope(n obj) (publicChannel, bool) {
	platform := str(n["type"])
	origin := "https://t.me/"
	if platform == "max" {
		origin = "https://max.ru/"
	}
	handle, ok := strings.CutPrefix(str(n["endpoint"]), origin)
	id := str(n["external_chat_id"])
	numeric, err := strconv.ParseInt(id, 10, 64)
	if !inboxType(platform) || !ok || !inboxHandle.MatchString(handle) || err != nil || numeric == 0 ||
		strconv.FormatInt(numeric, 10) != id || str(n["extraction_profile"]) != "" {
		return publicChannel{}, false
	}
	c := publicChannel{platform, handle, origin + handle + "/"}
	return c, inboxPolicy(c, asMap(n["article_url_policy"]))
}
