package prepare

import (
	"regexp"
	"strings"
	"unicode/utf8"
)

type ReviewRoute struct {
	Mode   string `json:"mode"`
	Reason string `json:"reason"`
}

const selectiveMode = "selective-v2"

var complexFact = regexp.MustCompile(`(^|[^а-яё])(не|нет|без|если|но|кроме|до|после|может|долж[а-яё]*|план[а-яё]*|предполаг[а-яё]*|вероят[а-яё]*|возмож[а-яё]*|пострада[а-яё]*|погиб[а-яё]*|авари[а-яё]*|суд[а-яё]*|пожар[а-яё]*|полиц[а-яё]*|уголов[а-яё]*|врач[а-яё]*|болез[а-яё]*|штраф[а-яё]*|миллион[а-яё]*|рубл[а-яё]*|около|более|менее)([^а-яё]|$)`)
var plainFact = regexp.MustCompile(`^[а-яё -]+$`)
var shortAliases = strings.NewReplacer("санкт-петербург", "петербург", "ленинградской области", "ленобласти", "ленинградская область", "ленобласть")
var localOpening = regexp.MustCompile(`^(в (?:петербурге|ленобласти)) (?:начала работу|открылась) (.+)$`)
var completedWork = regexp.MustCompile(`^(в (?:петербурге|ленобласти)) (?:завершили|закончили) (ремонт .+)$`)

func factForm(s string) string {
	s = strings.TrimSuffix(strings.TrimSpace(strings.ToLower(s)), ".")
	if !plainFact.MatchString(s) {
		return ""
	}
	s = shortAliases.Replace(strings.Join(strings.Fields(s), " "))
	s = localOpening.ReplaceAllString(s, "$1 открыли $2")
	s = completedWork.ReplaceAllString(s, "$1 завершили $2")
	return s
}

// Only after Project and the admission, rights, geography and freshness checks.
// Ambiguous equivalence always requires an independent decision.
func checkedRoute(m Material, d Draft, repaired bool) ReviewRoute {
	if repaired && len(d.Support) > 0 {
		return ReviewRoute{"required", "targeted_repair"}
	}
	return routeReview(m, d)
}

func routeReview(m Material, d Draft) ReviewRoute {
	require := func(reason string) ReviewRoute { return ReviewRoute{"required", reason} }
	for _, refs := range d.Support {
		if len(refs) > 1 {
			return require("linked_evidence")
		}
	}
	if d.Decision != "accept" || d.Confidence < 0.95 || len(d.Claims) != 2 || utf8.RuneCountInString(m.Text) > 550 {
		return require("complex_or_uncertain")
	}
	if complexFact.MatchString(strings.ToLower(m.Title + " " + m.Text + " " + d.Title + " " + d.Body)) {
		return require("sensitive_or_qualified")
	}
	if strings.TrimSpace(m.Text) != d.Claims[0].Quote+" "+d.Claims[1].Quote {
		return require("additional_context")
	}
	first := eventForm(d.Claims[0].Quote)
	title := eventForm(d.Title)
	if title == "" || title != first {
		return require("headline_inference")
	}
	for i, claim := range d.Claims {
		form := eventForm
		if i == 1 {
			form = func(text string) string { return detailForm(first, text) }
		}
		if claim.MaterialID != m.ID || form(claim.Text) == "" || form(claim.Text) != form(claim.Quote) {
			return require("claim_inference")
		}
	}
	return ReviewRoute{"skipped", "two_equivalent_facts"}
}
