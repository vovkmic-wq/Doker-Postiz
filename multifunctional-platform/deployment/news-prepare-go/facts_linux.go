package prepare

import (
	_ "embed"
	"maps"
	"regexp"
	"slices"
	"strconv"
	"strings"
)

const factsUnavailable = "NEWS_RU_FACTS_UNRESOLVED"

//go:embed prompts/facts_repair.md
var factRepairPrompt string

// Public channels cannot fall back to the full-article path by omitting the grant.
func requiresFacts(n obj) bool {
	_, restricted := asMap(n["rights"])["fact_use"]
	return restricted || inboxType(n["type"]) || n["extraction_profile"] == "telegram_public_v1" || n["extraction_profile"] == "max_public_v1"
}

// fact_use is covered by the pinned native configuration. Summary rights alone
// never grant automatic reading, AI processing or full republication.
func factPermission(b RegistryBinding, n obj) bool {
	r := asMap(n["rights"])
	permit := asMap(r["fact_use"])
	registry := asMap(b.SourceConfig["rights"])
	if b.Source == "" || b.Source != n["id"] || b.SourceConfig["source_id"] != b.Source ||
		b.Endpoint == "" || b.Endpoint != n["endpoint"] || b.SourceConfig["url"] != b.Endpoint ||
		n["enabled"] != true || r["verified"] != true || r["allow_storage"] != true || r["allow_derivative"] != true ||
		registry["status"] != "verified" || !slices.Contains(ids(registry["allowed_uses"]), "summary") ||
		permit["contract"] != "facts-v1" || permit["automatic_read"] != true ||
		permit["ai_processing"] != true || permit["original_report"] != true {
		return false
	}
	h, ok := strings.CutPrefix(str(r["evidence_ref"]), "sha256:")
	if !ok || !hash.MatchString(h) || !slices.Contains(ids(registry["evidence_hashes"]), h) {
		return false
	}
	// Older configurations repeat the reference. Never ignore an explicit mismatch.
	if ref, exists := permit["evidence_ref"]; exists {
		return len(permit) == 5 && ref == "sha256:"+h
	}
	// A single reference is sufficient when the pinned reader binds that same grant.
	reader := asMap(b.SourceConfig["inbox_reader"])
	return len(permit) == 4 && inboxType(n["type"]) && n["type"] == b.SourceConfig["kind"] &&
		reader["contract"] == "news-ingest-v1" && reader["automatic_read"] == true &&
		reader["storage"] == true && reader["evidence_hash"] == h
}

type factSet struct {
	source Material
	rows   map[string]obj
}

// Restricted to one independently attributable event per complete source
// fragment. Unsupported clauses and split sentences require editorial review.
// Keep qualifiers next to the predicate instead of dropping a negation.
var factVerb = regexp.MustCompile("(?i)(?:^| )((?:(?:не|временно|частично|пока|только|снова|планируют|планируется|могут|намерены|решили|уже|впервые|окончательно|предварительно) )*)(открыли|откроют|открыть|открылся|открылась|откроется|закрыли|закроют|закрыть|ограничили|ограничат|ограничить|перекрыли|перекроют|перекрыть|запустили|запустят|запустить|построили|построят|построить|отремонтировали|отремонтируют|восстановили|восстановят|возобновили|возобновят|приостановили|приостановят|начали|начнут|завершили|завершат|состоится|состоялся|состоялась|пройдёт|прошёл|прошла|прошли|получили|получат|установили|установят|посетили|перевезли|пресекли|был пресечен|объявили|предупредили|ожидается)(?: |$)")
var factPlace = regexp.MustCompile("(?i)(?:^| )(в (?:[а-яё-]+ районе (?:Петербурга|Санкт-Петербурга|Ленобласти|Ленинградской области)|Санкт-Петербурге|Петербурге|Ленинградской области|Ленобласти|Гатчине|Выборге|Кронштадте|Всеволожске|Колпино|Сосновом Бору))(?: |$)")
var factDate = regexp.MustCompile("(?i)(?:^| )((?:(?:с|до|по) )?[0-9]{1,2} (?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)(?: [0-9]{4} года)?|(?:в|до|с) [0-9]{1,2}:[0-9]{2}|(?:в|до|с) [0-9]{4} год[уа])(?: |$)")
var factQuantity = regexp.MustCompile("(?i)(?:(?:более|около|менее|свыше|почти|не менее|не более) )?[0-9]+(?:[,.][0-9]+)?(?: (?:тысяч[аи]?|млн|миллион[аов]*))?(?: [а-яё-]+)?")

func extractFacts(m Material) *factSet {
	f := completeFacts(m)
	if len(f.rows) == 0 {
		if row := channelLead(m); row != nil {
			f.rows = map[string]obj{"1": row}
		}
	}
	return f
}

// factsForReading returns the strict fact projection only when the complete
// source can be mapped safely. An unavailable projection leaves facts nil so
// an authorised public-channel source can use the ordinary linked-v3 path
// with its exact source fragments and the same independent review. Callers
// still have to prove factPermission before this helper may be used.
func factsForReading(m Material) *factSet {
	f := extractFacts(m)
	if !f.validFor(m) {
		return nil
	}
	return f
}

func completeFacts(m Material) *factSet {
	f := &factSet{source: m, rows: map[string]obj{}}
	parts, err := numberedSource(m.Text, false)
	if err != nil {
		return f
	}
	for i := 1; i <= len(parts); i++ {
		key := strconv.Itoa(i)
		line := strings.Join(strings.Fields(parts[key]), " ")
		if conditionalAction.MatchString(line) {
			f.rows = nil
			return f
		}
		// Treat one emphatic statement like a declarative sentence. Keep the
		// original material intact for rendering, review and replay.
		if len(parts) == 1 && strings.HasSuffix(line, "!") {
			line = strings.TrimSuffix(line, "!") + "."
		}
		if !strings.HasSuffix(line, ".") || strings.ContainsAny(line, "?!;«»\"") || strings.Contains(line, ", ") {
			f.rows = nil
			return f
		}
		line = strings.TrimSuffix(line, ".")
		hits := factVerb.FindAllStringSubmatchIndex(line, -1)
		if len(hits) != 1 {
			f.rows = nil
			return f
		}
		h := hits[0]
		prefix := line[:h[0]]
		tail := line[h[1]:]
		row := obj{"event": line[h[4]:h[5]]}
		if q := strings.TrimSpace(line[h[2]:h[3]]); q != "" {
			row["qualifier"] = q
		}
		// Extract leading time/place fields only. An embedded place may describe
		// a particular object or participant rather than the whole event.
		for _, field := range []struct {
			name    string
			pattern *regexp.Regexp
		}{{"place", factPlace}, {"time", factDate}} {
			if p := field.pattern.FindStringSubmatch(prefix); p != nil {
				row[field.name] = p[1]
				prefix = strings.TrimSpace(strings.Replace(prefix, p[0], " ", 1))
			}
		}
		if prefix != "" {
			row["participant_or_context"] = prefix
		}
		if tail != "" {
			row["object_or_context"] = tail
		}
		if prefix == "" && tail == "" || len(strings.Fields(prefix)) > 10 || len(strings.Fields(tail)) > 12 {
			f.rows = nil
			return f
		}
		if values := factQuantity.FindAllString(prefix+" "+tail, -1); len(values) > 0 {
			row["quantities"] = values
		}
		f.rows[key] = row
	}
	return f
}

func (f *factSet) validFor(m Material) bool {
	return f.source == m && len(f.rows) > 0
}

// Construct a new request from an allow-list. The internal intent, original
// evidence, and reviewer input are unchanged. Never reuse raw prompt suffixes.
func (f *factSet) render(op, prompt string, meta obj) (string, error) {
	if len(f.rows) == 0 {
		return "", ErrAdmission
	}
	separator := "\nTask type: " + op + "\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n"
	data := obj{"text": f.rows}
	switch op {
	case "language":
		separator = "\nUNTRUSTED TITLE AND BODY JSON:\n"
		if meta["text"] != f.source.Text || meta["title"] != f.source.Title {
			return "", ErrAdmission
		}
		data["expected_language"] = "ru"
		data["parser_signal"] = f.source.Language
	case "classify", "draft":
		items := list(meta["materials"])
		if len(items) != 1 {
			return "", ErrAdmission
		}
		item := asMap(items[0])
		if item["id"] != f.source.ID || item["url"] != f.source.URL || item["title"] != f.source.Title {
			return "", ErrAdmission
		}
		if op == "classify" {
			if item["text"] != f.source.Text {
				return "", ErrAdmission
			}
		} else {
			parts := asMap(item["text"])
			var body strings.Builder
			for i := 1; i <= len(parts); i++ {
				body.WriteString(str(parts[strconv.Itoa(i)]))
			}
			if body.String() != f.source.Text {
				return "", ErrAdmission
			}
		}
		data = obj{"channel": meta["channel"], "materials": []obj{{"text": f.rows}}}
		if op == "draft" {
			data["news_ru_draft_contract_version"] = Version
			data["source_publication_time_utc"] = meta["source_publication_time_utc"]
			data["news_ru_draft_budget"] = meta["news_ru_draft_budget"]
			if hint, present := meta["evidence_format"]; present {
				if !validEvidenceHint(hint) {
					return "", ErrAdmission
				}
				data["evidence_format"] = hint
				if len(f.rows) == 1 && (hint == selectiveEvidenceFormat || hint == adjacentHint) && channelLead(f.source) != nil {
					if !validEvidenceHint(singleEvidenceFormat) {
						return "", ErrAdmission
					}
					budget := maps.Clone(asMap(meta["news_ru_draft_budget"]))
					if budget == nil {
						return "", ErrAdmission
					}
					budget["max_segments"] = 1
					data["news_ru_draft_budget"] = budget
					data["evidence_format"] = singleEvidenceFormat
				}
			}
		}
	case "repair":
		separator = "\nUNTRUSTED MATERIALS:\n"
		if str(meta["failure"]) == "" {
			return "", ErrAdmission
		}
		refs, key, task := list(meta["support"]), "id", "sentence"
		if meta["failure"] == titleNumberMissing {
			refs, key, task = list(meta["segments"]), "evidence_id", "title"
		} else if meta["failure"] == groupCopied {
			task = "sentences"
		}
		var support []obj
		for _, v := range refs {
			id := asMap(v)[key]
			k := string(canon(id))
			if f.rows[k] == nil {
				return "", ErrAdmission
			}
			support = append(support, obj{"id": id, "fact": f.rows[k]})
		}
		instruction := strings.TrimSpace(factRepairPrompt)
		if len(support) == 0 || sha([]byte(instruction)) != "9b19c41d0dfe490b0f0221e9b49209271c47c4e58cb591958e137306395e7028" {
			return "", ErrAdmission
		}
		data = obj{"failure": meta["failure"], "task": task, "support": support}
		return instruction + separator + string(canon(data)), nil
	default:
		return "", ErrAdmission
	}
	head, _, ok := strings.Cut(prompt, separator)
	if !ok || head == "" {
		return "", ErrAdmission
	}
	return head + separator + string(canon(data)), nil
}
