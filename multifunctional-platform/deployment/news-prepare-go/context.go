package prepare

import (
	_ "embed"
	"reflect"
	"strings"
	"time"
	"unicode/utf8"
)

//go:embed prompts/focused_evidence.md
var focusedEvidence string

var selectiveEvidenceFormat = strings.TrimSpace(focusedEvidence)

const legacySelectiveEvidenceFormat = "Один ключ evidence_id на предложение. Для двух опор одного предложения укажи evidence_id: 1 и evidence_ids: [[1,2]]. Для двух предложений с разными опорами используй [[1],[2]]. Если состав проекта или участники указаны в соседних фрагментах, включи обе опоры для каждого такого факта, например [[1,2],[6,7]]. Сохраняй уточнения о категории транспорта и стадии проекта. Подставь реальные номера фрагментов."

func selectiveDraftContext(m Material, parts map[string]string, channel map[string]any) map[string]any {
	input := draftContext(m, parts, channel)
	input["news_ru_draft_budget"].(map[string]int)["max_segments"] = 3
	input["evidence_format"] = selectiveEvidenceFormat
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
