//go:build linux

package prepare

import (
	"regexp"
	"strconv"
	"strings"
)

// Risk screening precedes all equivalence rules. A match requests review, never rejection.
var v3GlobalRisk = regexp.MustCompile(`(?:^|[^\pL])(?:погиб|пострада|жертв|ранен|смерт|умер|скончал|пожар|дтп|авари|госпитал|врач|медицин|диагноз|лечен|заболев|лекарств|больниц|уголов|обвин|подозре|задержа|преступ|судеб|приговор|арест|штраф|мошен|полиц|финанс|кредит|ипотек|инвест|рубл|доллар|бюджет|выруч|прибыл[ьи]|акци[яий]|налог|процент|банк|тариф|противореч|опроверг|неподтвержд|отмен|перенес|перенёс|дезинформ|опроверж|уточнил)|[%₽$€]|(?:^|[^\pL])(?:суд|суда|суде)(?:$|[^\pL])`)
var v3Risk = regexp.MustCompile(`(?:^|[^\pL])(?:вопреки|уточня|предварительн|предполож|неподтвержд|вследствие|привело|повлек|из-за|поскольку|поэтому|несмотря|однако|исключен|отмен|перенес|перенёс)|[%₽$€]|(?:^|[^\pL])(?:суд|суда|суде|не|нет|но|если|без|кроме|только|может|возможно|вероятно|вместо|лишь|пока|якобы)(?:$|[^\pL])`)
var v3WeatherTitle = regexp.MustCompile(`^(?:(?:(?:начало|разгар|конец) (?:зимы|весны|лета|осени)|прогноз погоды|погода)(?: [—–-] |: ))?(в петербурге|в ленобласти) (?:потеплеет|похолодает) до [+−-]?[0-9]{1,2} (?:градус|градуса|градусов)[.]?$`)
var v3Weather = regexp.MustCompile(`^синоптики (?:обещают|прогнозируют|предсказывают) (дожди|дождь|снег|снегопад)(?: (в петербурге|в ленобласти))?$`)

// An unqualified short forecast may inherit one explicit location from its own weather headline.
func v3Forecast(m Material, d Draft) bool {
	if len(d.Claims) != 1 || strings.TrimSpace(m.Text) != d.Claims[0].Quote {
		return false
	}
	h := v3WeatherTitle.FindStringSubmatch(shortAliases.Replace(strings.ToLower(strings.Join(strings.Fields(m.Title), " "))))
	q := v3Weather.FindStringSubmatch(factForm(m.Text))
	c := v3Weather.FindStringSubmatch(factForm(d.Claims[0].Text))
	if h == nil || q == nil || c == nil || q[1] != c[1] || c[2] != h[1] || q[2] != "" && q[2] != h[1] {
		return false
	}
	return factForm(d.Title) == factForm(d.Claims[0].Text) || strings.TrimSpace(d.Title) == strings.TrimSpace(m.Title)
}

// routeV3 operates on the validated projection. Never waive admission or alter stored evidence.
func routeV3(m Material, d Draft, repaired bool) ReviewRoute {
	return routeV3Using(m, d, repaired, v3Equivalent)
}

func routeV3Using(m Material, d Draft, repaired bool, equivalent func(string, string) bool) ReviewRoute {
	require := func(reason string) ReviewRoute { return ReviewRoute{"required", reason} }
	if m.ID == "" || d.Decision != "accept" || !(d.Confidence >= 0.9 && d.Confidence <= 1) || len(d.Claims) < 1 || len(d.Claims) > 3 {
		return require("complex_or_uncertain")
	}
	context := strings.ToLower(m.Title + " " + d.Title + " " + strings.TrimSuffix(d.Body, footer(m.URL)))
	if v3GlobalRisk.MatchString(strings.ToLower(m.Text)+" "+context) || v3Risk.MatchString(context) {
		return require("sensitive_or_qualified")
	}
	if equivalentLead(m, d) {
		return ReviewRoute{"skipped", "channel_lead_equivalent"}
	}
	parts, err := numberedSource(m.Text, false)
	if err != nil || len(d.Support) > 0 && len(d.Support) != len(d.Claims) {
		return require("evidence_unconfirmed")
	}
	indices := map[string]int{}
	for k, v := range parts {
		idx, _ := strconv.Atoi(k)
		indices[strings.TrimSpace(v)] = idx
	}
	var body []string
	var first, firstRef string
	title := eventForm(d.Title)
	titleOK := false
	for i, c := range d.Claims {
		if c.MaterialID != m.ID || strings.TrimSpace(c.Text) == "" || c.Quote == "" {
			return require("evidence_unconfirmed")
		}
		body = append(body, c.Text)
		refs := []string{c.Quote}
		if len(d.Support) > 0 {
			refs = nil
			for _, r := range d.Support[i] {
				if r.Quote == "" || strings.TrimSpace(parts[strconv.Itoa(r.ID)]) != r.Quote {
					return require("evidence_unconfirmed")
				}
				refs = append(refs, r.Quote)
			}
			if strings.Join(refs, "\n") != c.Quote {
				return require("evidence_unconfirmed")
			}
		}
		matched := false
		for _, ref := range refs {
			if strings.Count(m.Text, ref) != 1 || !sentence.MatchString(ref) {
				return require("evidence_unconfirmed")
			}
			idx := indices[ref]
			if idx == 0 {
				return require("evidence_unconfirmed")
			}
			for j := idx - 1; j <= idx+1; j++ {
				if v3Risk.MatchString(strings.ToLower(parts[strconv.Itoa(j)])) {
					return require("sensitive_or_qualified")
				}
			}
			form := eventForm
			if i > 0 {
				form = func(s string) string { return detailForm(first, s) }
			}
			if (form(c.Text) != "" && form(c.Text) == form(ref)) || equivalent(c.Text, ref) {
				// Relative details must immediately follow the same anchor in both texts.
				if i == 0 {
					if firstRef != "" {
						return require("ambiguous_antecedent")
					}
					firstRef = ref
				} else if factForm(c.Text) != factForm(ref) || v3Relative.MatchString(normal(c.Text+" "+ref)) {
					before, _, found := strings.Cut(m.Text, ref)
					if i != 1 || firstRef == "" || !found || !strings.HasSuffix(strings.TrimSpace(before), firstRef) {
						return require("ambiguous_antecedent")
					}
				}
				matched = true
			}
		}
		if !matched && !v3Forecast(m, d) {
			return require("claim_inference")
		}
		if i == 0 {
			first = eventForm(c.Text)
		}
		if (title != "" && title == eventForm(c.Text)) || equivalent(d.Title, c.Text) {
			titleOK = true
		}
	}
	text := strings.TrimSpace(strings.TrimSuffix(d.Body, footer(m.URL)))
	if strings.Join(strings.Fields(text), " ") != strings.Join(strings.Fields(strings.Join(body, " ")), " ") {
		return require("body_mismatch")
	}
	if v3Forecast(m, d) {
		return ReviewRoute{"skipped", "forecast_headline_location"}
	}

	if !titleOK {
		return require("headline_inference")
	}
	if repaired {
		return ReviewRoute{"skipped", "repaired_equivalent_evidence"}
	}
	return ReviewRoute{"skipped", "equivalent_evidence"}
}

var v3Relative = regexp.MustCompile(` (?:там|здесь|это|их|ему|нему|ней|ним|них|он|она|они|его|ее|её) `)

// Compare aligned tokens, preserving order, qualifiers, punctuation and the
// event attached to each quantity. Never compare an unordered bag of words.
var v3Measure = regexp.MustCompile(`^[0-9]+(?:[.,][0-9]+)? (?:км|километр(?:а|ов)?|м|метр(?:а|ов)?)$`)
var v3Token = regexp.MustCompile(`[\pL\pN]+(?:[.,][0-9]+)?|[^\s]`)

func v3Aligned(text string) []string {
	s := strings.TrimSuffix(strings.TrimSpace(strings.ToLower(text)), ".")
	return alignedWords(s)
}

func alignedWords(s string) []string {
	s = strings.ReplaceAll(s, "санкт-петербург", "петербург")
	words := v3Token.FindAllString(s, -1)
	var result []string
	for i := 0; i < len(words); i++ {
		w := words[i]
		if i+1 < len(words) {
			pair := w + " " + words[i+1]
			if (i == 0 || !quantity.MatchString(words[i-1])) && v3Measure.MatchString(pair) {
				if n, ok := factTokens(pair); ok && len(n) == 1 {
					result = append(result, "measure:"+n[0])
					i++
					continue
				}
			}
			switch pair {
			case "ленинградской области":
				w = "ленобласти"
				i++
			case "ленинградская область":
				w = "ленобласть"
				i++
			case "закончили ремонт":
				w = "завершили"
			}
		}
		switch w {
		case "сообщила":
			w = "рассказала"
		case "сообщил":
			w = "рассказал"
		case "сообщили":
			w = "рассказали"
		case "запланировали":
			w = "наметили"
		}
		result = append(result, w)
	}
	return result
}
func v3Equivalent(a, b string) bool {
	return equivalentUsing(a, b, calendarAligned)
}

// Keep dates in their original positions. A generated date token cannot be
// produced by the ordinary tokenizer, even from a literal "date:..." input.
func calendarAligned(text string) []string {
	s := strings.TrimSuffix(strings.Join(strings.Fields(strings.ToLower(text)), " "), ".")
	var out []string
	last := 0
	for _, span := range calendarDate.FindAllStringIndex(s, -1) {
		start, end := span[0], span[1]
		if start < last || (start > 0 && s[start-1] != ' ') {
			return nil
		}
		tokens, ok := factTokens(s[start:end])
		if !ok || len(tokens) != 1 || !strings.HasPrefix(tokens[0], "date:") {
			return nil
		}
		if strings.HasPrefix(s[end:], " года") {
			end += len(" года")
		}
		if end < len(s) && !strings.ContainsRune(" ,;:", rune(s[end])) {
			return nil
		}
		out = append(out, alignedWords(s[last:start])...)
		out = append(out, tokens[0])
		last = end
	}
	return append(out, alignedWords(s[last:])...)
}

func equivalentUsing(a, b string, align func(string) []string) bool {
	if strings.ContainsAny(a+b, "?!") || !signedValuesMatch(a, b) || !signedValuesMatch(b, a) {
		return false
	}
	x, y := align(a), align(b)
	if len(x) == 0 || len(x) != len(y) {
		return false
	}
	for i := range x {
		if x[i] != y[i] {
			return false
		}
	}
	return true
}
