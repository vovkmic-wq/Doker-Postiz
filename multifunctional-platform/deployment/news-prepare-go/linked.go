package prepare

import (
	_ "embed"
	"regexp"
	"strconv"
	"strings"
)

//go:embed prompts/linked_draft.md
var linkedDraft string

//go:embed prompts/selective_v3_draft.md
var selectiveDraft string

//go:embed prompts/linked_repair.md
var linkedRepair string

//go:embed prompts/linked_copy.md
var linkedCopy string

func copyInstruction() string { return strings.TrimSpace(linkedCopy) }
func validCopyInstruction() bool {
	return sha([]byte(copyInstruction())) == "266650ad66962ff9b58e6113b686291c8255325e3e56f19af085f01c073db04e"
}

func validLinkedPrompts() bool {
	return sha([]byte(strings.TrimSpace(linkedDraft))) == "175b1832e4dc405a0b2c1359929d57ac4b70222ad1a22088ea2e22d2e685632a" && sha([]byte(strings.TrimSpace(linkedRepair))) == "785ba20932f4ab4f6145cb054a29a427e728484d2e4a98d0f47dac8601e1d9b4"
}

type Support struct {
	ID    int    `json:"id"`
	Quote string `json:"quote"`
}

// Only split a redundant flat list when each position independently
// identifies exactly the same primary fragment. Keep the receipt immutable.
func positionalLinks(a Raw, v3 bool) (Raw, bool) {
	n := len(a.Segments)
	if !v3 || n < 2 || n > 3 || len(a.Links) != 1 || len(a.Links[0]) != n {
		return a, false
	}
	rows := make([][]int, n)
	seen := map[int]bool{}
	for i, id := range a.Links[0] {
		if id <= 0 || seen[id] || id != a.Segments[i].EvidenceID {
			return a, false
		}
		rows[i] = []int{id}
		seen[id] = true
	}
	a.Links = rows
	return a, true
}

func disputeContext(m Material, a Raw, reason string) obj {
	d := Draft{Title: a.Title}
	parts, _ := numberedSource(m.Text, false)
	for i, s := range a.Segments {
		refs, _ := linkedParts(a, parts, i)
		d.Support = append(d.Support, refs)
		var quotes []string
		for _, ref := range refs {
			quotes = append(quotes, ref.Quote)
		}
		d.Claims = append(d.Claims, Claim{s.Text, strings.Join(quotes, "\n"), m.ID})
	}
	ctx := reviewContext(m, d)
	ctx["diagnostic_failure"] = reason
	return ctx
}

var cityOnly = regexp.MustCompile(` (?:в (?:санкт )?петербурге|в северной столице|в городе на неве) `)
var planned = regexp.MustCompile(` (?:планиру|готовят|собира|намерен|предстоит)`)
var doneOpening = regexp.MustCompile(` (?:открыли|открылась|открылся|открылась|заработала|заработал) `)

func linkedParts(a Raw, parts map[string]string, i int) ([]Support, error) {
	if len(a.Links) != len(a.Segments) || i < 0 || i >= len(a.Links) {
		return nil, quoteErr
	}
	ids := a.Links[i]
	if len(ids) < 1 || len(ids) > 3 || ids[0] != a.Segments[i].EvidenceID {
		return nil, quoteErr
	}
	var result []Support
	seen := map[int]bool{}
	for _, id := range ids {
		q := strings.TrimSpace(parts[strconv.Itoa(id)])
		if q == "" || seen[id] {
			return nil, quoteErr
		}
		seen[id] = true
		result = append(result, Support{id, q})
	}
	return result, nil
}

func linkedEvidence(m Material, a Raw, parts map[string]string, i int) (string, error) {
	refs, err := linkedParts(a, parts, i)
	if err != nil {
		return "", err
	}
	line := a.Segments[i].Text
	var quotes []string
	for _, ref := range refs {
		if strings.Count(m.Text, ref.Quote) != 1 {
			return "", quoteErr
		}
		quotes = append(quotes, ref.Quote)
	}
	q := strings.Join(quotes, "\n")
	if !factNumbers(line, q) {
		return "", quoteErr
	}
	// A number in another sentence does not establish a local count.
	for _, n := range decimal.FindAllString(line, -1) {
		if len(n) >= 4 || !cityOnly.MatchString(normal(line)) {
			continue
		}
		for _, ref := range refs {
			if strings.Contains(normal(ref.Quote), " "+n+" ") && !cityOnly.MatchString(normal(ref.Quote)) && strings.Contains(normal(m.Text), " ленобласти ") {
				return "", quoteErr
			}
		}
	}
	if doneOpening.MatchString(normal(line)) && planned.MatchString(normal(q)) && !doneOpening.MatchString(normal(q)) {
		return "", quoteErr
	}
	return q, nil
}
