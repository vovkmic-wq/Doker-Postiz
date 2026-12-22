package prepare

import (
	_ "embed"
	"maps"
	"reflect"
	"regexp"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"
)

//go:embed prompts/focused_evidence.md
var focusedEvidence string

//go:embed prompts/linked_facts_v2.md
var linkedFactsV2 string

//go:embed prompts/adjacent_evidence.md
var adjacentEvidence string

var adjacentHint = strings.TrimSpace(adjacentEvidence)
var addressEnd = regexp.MustCompile(`(?i)(^|\s)д\.$`)
var referredShare = regexp.MustCompile(`(?i)(на них|из них|на их долю|из этого числа)\s+[^.!?]{0,64}[0-9]`)

func adjacentContext(parts map[string]string) bool {
	// Normalize typography only for detection, never for a stored quote.
	line := func(i int) string { return strings.Join(strings.Fields(parts[strconv.Itoa(i)]), " ") }
	for i := 2; i <= len(parts); i++ {
		next := line(i)
		if referredShare.MatchString(next) || len(next) > 0 && next[0] >= '0' && next[0] <= '9' && addressEnd.MatchString(line(i-1)) {
			return true
		}
	}
	return false
}

//go:embed prompts/one_fact.md
var oneFact string

//go:embed prompts/regional_scope.md
var priorRegionalScope string

//go:embed prompts/regional_routes.md
var regionalScope string

func validRegionalScope(scope any) bool {
	s, ok := scope.(string)
	if !ok {
		return false
	}
	return s == strings.TrimSpace(regionalScope) && sha([]byte(s)) == "5540ac64227af8f36f55e1eb4b4f8720e16538ea8118b7150e88c8e17e959ddc" ||
		s == strings.TrimSpace(priorRegionalScope) && sha([]byte(s)) == "faf319d60cdfba761412c040e008501043a905bbcca5570abd99ff57471a2893"
}

var singleEvidenceFormat = strings.TrimSpace(oneFact)

// Both writer stages must use the same definition of local relevance.
// The signed channel itself and the review input must stay unchanged.
func regionalChannel(channel obj) obj {
	if channel["geography"] == nil {
		return channel
	}
	view := maps.Clone(channel)
	view["regional_scope"] = strings.TrimSpace(regionalScope)
	return view
}

var previousFocusedFormat = strings.TrimSpace(focusedEvidence)
var selectiveEvidenceFormat = strings.TrimSpace(linkedFactsV2)

func validEvidenceHint(hint any) bool {
	return hint == legacySelectiveEvidenceFormat ||
		hint == adjacentHint && sha([]byte(adjacentHint)) == "b99be5892e155a31a9c21f40fcb0b2d1686ab3bcaaf21496f8868b82c891b963" ||
		hint == singleEvidenceFormat && sha([]byte(singleEvidenceFormat)) == "cfe98df4fd35e7edbbf416ff66e90f203c0a311e1dce1f9e0bf38449e54d5f12" ||
		hint == previousFocusedFormat && sha([]byte(previousFocusedFormat)) == "282ce16048df471005328b955afa275488b15013b1f17028e988733dc5a5fee1" ||
		hint == selectiveEvidenceFormat && sha([]byte(selectiveEvidenceFormat)) == "9388d8c32ef4b6157b85b29010200c084d4a6f167356e7ffda521e1f2c40498d"
}

const legacySelectiveEvidenceFormat = "Один ключ evidence_id на предложение. Для двух опор одного предложения укажи evidence_id: 1 и evidence_ids: [[1,2]]. Для двух предложений с разными опорами используй [[1],[2]]. Если состав проекта или участники указаны в соседних фрагментах, включи обе опоры для каждого такого факта, например [[1,2],[6,7]]. Сохраняй уточнения о категории транспорта и стадии проекта. Подставь реальные номера фрагментов."

func selectiveDraftContext(m Material, parts map[string]string, channel map[string]any) map[string]any {
	input := draftContext(m, parts, regionalChannel(channel))
	// Numbered splits even a single short sentence for legacy claims.
	// The linked writer actually sees the unsplit form in fullRequest.
	if visible, err := numberedSource(m.Text, false); err == nil && len(visible) == 1 {
		input["news_ru_draft_budget"].(map[string]int)["max_segments"] = 1
		input["evidence_format"] = singleEvidenceFormat
		return input
	}
	input["news_ru_draft_budget"].(map[string]int)["max_segments"] = 3
	input["evidence_format"] = selectiveEvidenceFormat
	if adjacentContext(parts) {
		input["evidence_format"] = adjacentHint
	}
	return input
}

func priorAdjacentContext(m Material, parts map[string]string, channel obj) obj {
	input := selectiveDraftContext(m, parts, channel)
	if input["evidence_format"] == adjacentHint {
		input["evidence_format"] = selectiveEvidenceFormat
	}
	return input
}

func draftContext(m Material, parts map[string]string, channel map[string]any) map[string]any {
	minimal := map[string]any{}
	for k, v := range channel {
		if k != "budget" && k != "growth" && k != "monetization" {
			minimal[k] = v
		}
	}
	if reflect.DeepEqual(minimal["include_topics"], minimal["geography"]) {
		delete(minimal, "include_topics")
	}
	n := utf8.RuneCountInString(footer(m.URL))
	return map[string]any{"channel": minimal, "materials": []map[string]any{{"id": m.ID, "title": m.Title, "text": parts, "url": m.URL, "language": m.Language, "published_at": float64(m.Published.UnixMicro()) / 1e6}},
		"news_ru_draft_contract_version": Version, "source_publication_time_utc": m.Published.UTC().Format(time.RFC3339Nano),
		"news_ru_draft_budget": map[string]int{"max_body_chars": 4000, "max_segments": 2, "footer_chars": n, "paragraph_separator_chars": 2, "max_content_chars": max(0, 4000-n), "aim_lead_chars": 130, "max_max_body_chars": 4000, "max_telegram_utf16_units": 4096}}
}
