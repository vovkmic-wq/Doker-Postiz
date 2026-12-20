// Package prepare implements the isolated NEWS RU 0.15.28 V18 projection.
package prepare

import (
	"crypto/sha256"
	"errors"
	"fmt"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"
	"unicode"
	"unicode/utf16"
	"unicode/utf8"
)

const previousVersion = "news-ru-draft-segments-v17"
const Version = "news-ru-draft-segments-v18"
const Writer = "proxmox/qwen35-9b"
const Reviewer = "proxmox/qwen25-coder-7b"

func ValidateInstruction(task, prompt string) error {
	return validateVersionedInstruction(Version, task, prompt)
}

func validateVersionedInstruction(version, task, prompt string) error {
	if version != Version && version != previousVersion {
		return errors.New("NEWS_RU_PROMPT_PIN_MISMATCH")
	}
	expected := map[string]string{"draft": "eead0c4c8ebf84a91282f281f4b85283927c71f194699c2fbebb6cdb4916c16d", "verify": "18e91e0261bde7cd3f8d018631eb79e65281836f67d4eaebfc38371a6cde0612"}[task]
	if version == Version {
		expected = map[string]string{"draft": "464101075b2146a546e3d06e8bbcc39f0462c2bb26f30ed41111883028465680", "verify": "1909bcadaeb619bb98c555ac2be2120f4d35dd1fb3f32f7b5e0045d3bb34d4fc"}[task]
	}
	if task == "classify" {
		expected = "896254b6f6a16efac6d5b7b85ae56adb5a26dad42b60d8f5bb97e1f7bed373b1"
	}
	if fmt.Sprintf("%x", sha256.Sum256([]byte(strings.TrimRightFunc(strings.ReplaceAll(prompt, "\r\n", "\n"), unicode.IsSpace)))) != expected {
		return errors.New("NEWS_RU_PROMPT_PIN_MISMATCH")
	}
	return nil
}

var sentence = regexp.MustCompile(`[.!?…][»”’")\]]*$`)
var decimal = regexp.MustCompile(`[0-9]+(?:[.,][0-9]+)?%?`)
var emergency = regexp.MustCompile(`^https://(?:47|78)\.mchs\.gov\.ru/deyatelnost/press-centr/novosti/[0-9]+/?$`)
var quoteErr = errors.New("NEWS_RU_DRAFT_QUOTE_INVALID")

// Numbered preserves whitespace and Unicode code-point offsets for evidence replay.
func Numbered(text string) (map[string]string, error) {
	return numberedSource(text, true)
}

func numberedSource(text string, legacySplit bool) (map[string]string, error) {
	r := []rune(text)
	type token struct{ start, end, next int }
	var words []token
	for i := 0; i < len(r); {
		if unicode.IsSpace(r[i]) {
			i++
			continue
		}
		a := i
		for i < len(r) && !unicode.IsSpace(r[i]) {
			i++
		}
		if i-a > 240 {
			return nil, quoteErr
		}
		b := i
		for i < len(r) && unicode.IsSpace(r[i]) {
			i++
		}
		words = append(words, token{a, b, i})
	}
	if len(words) == 0 {
		return nil, errors.New("NEWS_RU_DRAFT_RAW_INVALID")
	}
	result := map[string]string{}
	start := 0
	add := func(i int) { result[strconv.Itoa(len(result)+1)] = string(r[start:i]); start = i }
	for i, w := range words {
		if w.start > start && w.end-start > 240 && strings.TrimSpace(string(r[start:w.start])) != "" {
			cut := w.start
			for _, v := range words[max(0, i-6):i] {
				if v.start-start >= 120 && w.end-v.start <= 240 {
					cut = v.start
					break
				}
			}
			add(cut)
		}
		if sentence.MatchString(string(r[w.start:w.end])) || strings.ContainsAny(string(r[w.end:w.next]), "\r\n") {
			add(w.next)
		}
	}
	if start < len(r) {
		add(len(r))
	}
	if legacySplit && len(result) == 1 && text == strings.TrimSpace(text) && len(words) > 1 {
		cut := 0
		for _, w := range words[1:] {
			if min(w.start, len(r)-w.start) > min(cut, len(r)-cut) {
				cut = w.start
			}
		}
		result["1"] = string(r[:cut])
		result["2"] = string(r[cut:])
	}
	return result, nil
}

type Material struct {
	ID, Title, Text, URL, Language string
	Published                      time.Time
}
type Segment struct {
	Text       string `json:"text"`
	EvidenceID int    `json:"evidence_id"`
}
type Raw struct {
	Links      [][]int        `json:"evidence_ids,omitempty"`
	Title      string         `json:"title"`
	Segments   []Segment      `json:"segments"`
	Decision   string         `json:"decision"`
	Confidence float64        `json:"confidence"`
	Reasons    []string       `json:"reason_codes"`
	Payload    map[string]int `json:"payload"`
}
type Claim struct {
	Text       string `json:"text"`
	Quote      string `json:"quote"`
	MaterialID string `json:"material_id"`
}
type Draft struct {
	Support    [][]Support    `json:"support,omitempty"`
	Title      string         `json:"title"`
	Body       string         `json:"body"`
	Language   string         `json:"language"`
	Sources    []string       `json:"source_ids"`
	Decision   string         `json:"decision"`
	Claims     []Claim        `json:"claims"`
	Confidence float64        `json:"confidence"`
	Reasons    []string       `json:"reason_codes"`
	Payload    map[string]int `json:"payload"`
}

func footer(link string) string {
	prefix := ""
	if strings.HasPrefix(strings.ToLower(link), "https://spb.aif.ru/") {
		prefix = "АиФ Петербург — https://www.aif.ru/\n"
	}
	if emergency.MatchString(link) {
		prefix = "МЧС России, сокращено и адаптировано. CC BY 4.0 — https://creativecommons.org/licenses/by/4.0/deed.ru\n"
	}
	return prefix + "Источник: " + link
}

// Match the entire year expression. A short end year is not a standalone count.
var yearSpan = regexp.MustCompile(`(^|[[:space:]])(20[0-9]{2})[-–—]([0-9]{2}|20[0-9]{2})[[:space:]]+годах([.,;:!?»)]|[[:space:]]|$)`)

func matchYearSpan(line, quote string) (string, string) {
	if q := yearSpan.FindStringSubmatch(quote); q != nil && len(q[3]) == 2 && q[3] > q[2][2:] {
		if l := yearSpan.FindStringSubmatch(line); l != nil && l[2] == q[2] && (l[3] == q[3] || l[3] == "20"+q[3]) {
			line = strings.Replace(line, l[0], " ", 1)
		}
		quote = strings.Replace(quote, q[0], " ", 1)
	}
	return line, quote
}

func hasNumbers(line, quote string) bool {
	line, quote = matchYearSpan(line, quote)
	allowed := map[string]bool{}
	for _, n := range decimal.FindAllString(quote, -1) {
		allowed[n] = true
	}
	for _, n := range decimal.FindAllString(line, -1) {
		if !allowed[n] {
			return false
		}
	}
	return true
}
func russian(line string) bool {
	letters, ru := 0, 0
	for _, r := range line {
		if unicode.IsControl(r) {
			return false
		}
		if unicode.IsLetter(r) {
			letters++
		}
		if unicode.In(r, unicode.Cyrillic) {
			ru++
		}
	}
	return ru > 0 && ru*5 >= letters*4 && !strings.Contains(line, "Источник:") && !strings.Contains(line, "://")
}

var partial = regexp.MustCompile(`(?:^|[^а-яё])не\s+все(?:$|[^а-яё])`)
var punctuation = regexp.MustCompile(`[^\pL\pN]+`)

func normal(line string) string {
	return " " + strings.TrimSpace(punctuation.ReplaceAllString(strings.ToLower(line), " ")) + " "
}

func Project(m Material, raw Raw) (Draft, error) {
	return projectPolicy(m, raw, false)
}

func projectPolicy(m Material, raw Raw, v3 bool) (Draft, error) {
	raw, _ = positionalLinks(raw, v3)
	invalid := errors.New("NEWS_RU_DRAFT_RAW_INVALID")
	u, err := url.Parse(m.URL)
	linked := raw.Links != nil
	n := len(raw.Segments)
	validCount := n == 2 || linked && (n == 1 || v3 && n == 3)
	if err != nil || u.Scheme != "https" || u.Hostname() == "" || u.User != nil || u.Port() != "" || m.ID == "" || m.Published.IsZero() || !russian(raw.Title) || raw.Decision != "accept" || !validCount || len(raw.Reasons) != 0 || raw.Reasons == nil || !(raw.Confidence >= 0 && raw.Confidence <= 1) || raw.Payload == nil {
		return Draft{}, invalid
	}
	for k, v := range raw.Payload {
		if k != "optional_trailing_segments" || v != 0 {
			return Draft{}, invalid
		}
	}
	parts, e := numberedSource(m.Text, !linked)
	if e != nil {
		return Draft{}, e
	}
	d := Draft{Title: raw.Title, Language: "ru", Sources: []string{m.ID}, Confidence: raw.Confidence, Decision: "accept", Reasons: []string{}, Payload: raw.Payload}
	for idx, s := range raw.Segments {
		q := strings.TrimSpace(parts[strconv.Itoa(s.EvidenceID)])
		if linked {
			q, e = linkedEvidence(m, raw, parts, idx)
			if e != nil {
				return Draft{}, e
			}
			refs, _ := linkedParts(raw, parts, idx)
			d.Support = append(d.Support, refs)
		} else if q == "" || strings.Count(m.Text, q) != 1 || !hasNumbers(s.Text, q) {
			return Draft{}, quoteErr
		}
		if !russian(s.Text) || !sentence.MatchString(s.Text) {
			return Draft{}, invalid
		}
		if partial.MatchString(strings.ToLower(q)) && !partial.MatchString(strings.ToLower(s.Text)) {
			return Draft{}, errors.New("NEWS_RU_QUALIFIER_CHANGED")
		}
		if strings.Contains(normal(m.Text), normal(s.Text)) {
			return Draft{}, errors.New("NEWS_RU_SENTENCE_COPIED")
		}
		d.Claims = append(d.Claims, Claim{s.Text, q, m.ID})
		d.Body += s.Text + "\n\n"
	}
	exactHeadline := v3 && linked && d.Title == m.Title
	if (!linked && !hasNumbers(d.Title, d.Body)) || (linked && !exactHeadline && !factNumbers(d.Title, d.Body)) {
		return Draft{}, quoteErr
	}
	d.Body += footer(m.URL)
	full := d.Title + "\n\n" + d.Body
	if utf8.RuneCountInString(full) > 4000 || len(utf16.Encode([]rune(full))) > 4096 {
		return Draft{}, errors.New("NEWS_RU_DRAFT_BUDGET_EXCEEDED")
	}
	return d, nil
}

func reviewContext(m Material, d Draft) map[string]any {
	ctx := previousReviewContext(m, d)
	if len(d.Support) > 0 {
		ctx["Фрагменты по утверждениям"] = d.Support
	}
	delete(ctx, "Заголовок источника")
	ctx["Оригинал"] = map[string]string{"Заголовок источника": m.Title, "Полный текст": m.Text}
	ctx["news_ru_draft_contract_version"] = Version
	return ctx
}

func previousReviewContext(m Material, d Draft) map[string]any {
	var lines []map[string]string
	for _, c := range d.Claims {
		lines = append(lines, map[string]string{"Текст": c.Text, "Опора": c.Quote})
	}
	return map[string]any{"Оригинал": m.Text, "Заголовок источника": m.Title, "Заголовок заметки": d.Title, "Абзацы": lines, "source_publication_time_utc": m.Published.UTC().Format(time.RFC3339Nano), "news_ru_draft_contract_version": previousVersion}
}
