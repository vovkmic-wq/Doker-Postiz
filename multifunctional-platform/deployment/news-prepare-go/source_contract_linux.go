package prepare

import (
	"crypto/sha256"
	"fmt"
	"net/url"
	"regexp"
	"slices"
	"strings"
	"time"
	"unicode/utf8"
)

var parserTag = regexp.MustCompile("^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")

func sourceURL(s string) bool {
	u, e := url.Parse(s)
	return e == nil && (u.Scheme == "http" || u.Scheme == "https") && u.Hostname() != "" && u.User == nil && u.Fragment == ""
}
func sourceTime(s string) bool {
	t, e := time.Parse(time.RFC3339Nano, s)
	if e != nil || t.Year() < 1 || t.Nanosecond()%1000 != 0 {
		return false
	}
	layout := "2006-01-02T15:04:05"
	if t.Nanosecond() != 0 {
		layout += ".000000"
	}
	return t.UTC().Format(layout+"Z") == s
}

// Python serializes these separators literally. Preserve an escaped backslash
// before a literal "u2028" or "u2029" in a cursor.
func sourceHash(page obj) string { return sourceHashValue(page) }
func sourceHashValue(page any) string {
	data := canon(page)
	sum := sha256.New()
	for i := 0; i < len(data); i++ {
		if data[i] == '\\' && i+1 < len(data) {
			if i+6 <= len(data) {
				switch string(data[i : i+6]) {
				case "\\u2028":
					sum.Write([]byte("\u2028"))
					i += 5
					continue
				case "\\u2029":
					sum.Write([]byte("\u2029"))
					i += 5
					continue
				}
			}
			sum.Write(data[i : i+2])
			i++
			continue
		}
		sum.Write(data[i : i+1])
	}
	return fmt.Sprintf("%x", sum.Sum(nil))
}

// Validate the complete, verified subset of SourceObservation/v1 used by NEWS.
func validSourcePage(p obj, instance, source, stored string) bool {
	if p["contract"] != "SourceObservation/v1" || p["instance_id"] != instance || p["source_id"] != source || !receiptPart.MatchString(instance) || !receiptPart.MatchString(source) || !parserTag.MatchString(str(p["parser_version"])) || !sourceURL(str(p["url"])) || !sourceTime(str(p["fetched_at"])) || p["completeness"] != "complete" {
		return false
	}
	cursor, ok := p["cursor"]
	if !ok {
		return false
	}
	if cursor != nil {
		v, ok := cursor.(string)
		if !ok || utf8.RuneCountInString(v) > 2048 {
			return false
		}
	}
	fields := 10
	for _, k := range []string{"published_at", "updated_at"} {
		if value, ok := p[k]; ok {
			fields++
			if !sourceTime(str(value)) {
				return false
			}
		}
	}
	r := asMap(p["rights"])
	basis := str(r["basis"])
	evidence := ids(r["evidence_hashes"])
	if r["status"] != "verified" || strings.TrimSpace(basis) == "" || utf8.RuneCountInString(basis) > 512 || len(evidence) == 0 {
		return false
	}
	for _, h := range evidence {
		if !strings.HasPrefix(h, "sha256:") || !hash.MatchString(h[7:]) {
			return false
		}
	}
	rightsFields := 3
	if link, ok := r["license_url"]; ok {
		rightsFields++
		if !sourceURL(str(link)) {
			return false
		}
	}
	if len(r) != rightsFields {
		return false
	}
	if v, ok := p["license_terms"]; ok {
		fields++
		terms := asMap(v)
		if len(terms) != 2 || p["url"] != r["license_url"] || !hash.MatchString(str(terms["sha256"])) || !slices.Contains(evidence, "sha256:"+str(terms["sha256"])) {
			return false
		}
		var format string
		switch p["url"] {
		case "https://47news.ru/pages/14/":
			format = "47news-terms-html-v1"
		case "https://pro-volhov.ru/privacy-policy/":
			format = "pro-volhov-terms-html-v1"
		case "https://47.mchs.gov.ru/deyatelnost/press-centr/novosti", "https://78.mchs.gov.ru/deyatelnost/press-centr/novosti":
			format = "mchs-regional-cc-by-v1"
		default:
			return false
		}
		if terms["format"] != format {
			return false
		}
	}
	return len(p) == fields && sourceHash(p) == stored
}
