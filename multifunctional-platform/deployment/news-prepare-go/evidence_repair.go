package prepare

import (
	_ "embed"
	"regexp"
	"slices"
	"strconv"
	"strings"
)

//go:embed prompts/link_repair.md
var linkRepairPrompt string

//go:embed prompts/link_repair_single.md
var singleLinkPrompt string

func singleLinkInput(input []byte) bool {
	doc := parseDoc(input)
	parts, _ := doc["fragments"].(obj)
	text, _ := parts["1"].(string)
	return doc["failure"] == linkConflict && len(parts) == 1 && strings.TrimSpace(text) != ""
}

const linkConflict = "NEWS_RU_LINK_CONFLICT"

//go:embed prompts/copy_repair.md
var repairPrompt string

//go:embed prompts/title_repair.md
var titleRepairPrompt string

//go:embed prompts/grouped_repair.md
var groupedRepairPrompt string

const groupCopied = "NEWS_RU_GROUP_COPIED"

const titleNumberMissing = "NEWS_RU_TITLE_NUMBER_MISSING_IN_BODY"

func repairInstruction() string { return strings.TrimSpace(repairPrompt) }
func validRepairPrompt() bool {
	return sha([]byte(repairInstruction())) == "dc5382b9e0e8ab3e6a38d295f69f6fb6fdf491179cf0f14ca371c4c5a5582cd7"
}

var insideSettlement = regexp.MustCompile(` в (?:границах|пределах) насел[её]нн(?:ых пунктов|ого пункта) `)
var outsideSettlement = regexp.MustCompile(` (?:за (?:границами|пределами)|вне границ) насел[её]нн(?:ых пунктов|ого пункта) `)

var boundaryBreak = regexp.MustCompile(`[,;\n]+|\s+(?:а|но|и)\s+`)

// Require an unambiguous clause for each action when both scopes occur.
// The order of the supporting fragments need not match the paraphrase.
func actionScope(text, action string) int {
	scope := 0
	for _, clause := range boundaryBreak.Split(strings.ToLower(text), -1) {
		q := normal(clause)
		if !strings.Contains(q, action) {
			continue
		}
		in, out := insideSettlement.MatchString(q), outsideSettlement.MatchString(q)
		if in == out {
			return 0
		}
		current := 1
		if out {
			current = -1
		}
		if scope != 0 && scope != current {
			return 0
		}
		scope = current
	}
	return scope
}

// A scope in one fragment cannot support an action from the opposite scope.
func boundaryConflict(m Material, d Draft) bool {
	source := normal(m.Text)
	if !insideSettlement.MatchString(source) && !outsideSettlement.MatchString(source) {
		return false
	}
	for _, claim := range d.Claims {
		line, evidence := normal(claim.Text), normal(claim.Quote)
		in, out := insideSettlement.MatchString(line), outsideSettlement.MatchString(line)
		if in && !insideSettlement.MatchString(evidence) || out && !outsideSettlement.MatchString(evidence) {
			return true
		}
		if in && out {
			for _, action := range []string{" исключ", " распростран"} {
				if strings.Contains(line, action) {
					scope := actionScope(claim.Text, action)
					if scope == 0 || scope != actionScope(claim.Quote, action) {
						return true
					}
				}
			}
			continue
		}
		if !in && !out {
			continue
		}
		for _, ref := range strings.Split(claim.Quote, "\n") {
			q := normal(ref)
			if out && insideSettlement.MatchString(q) || in && outsideSettlement.MatchString(q) {
				for _, action := range []string{" исключ", " распростран"} {
					if strings.Contains(line, action) && strings.Contains(q, action) {
						return true
					}
				}
			}
		}
	}
	return false
}

func unsupportedSequence(m Material, d Draft) bool {
	if boundaryConflict(m, d) {
		return true
	}
	source := normal(m.Title + " " + m.Text)
	if !strings.Contains(source, " планируют ") || strings.Contains(source, " после ") || strings.Contains(source, " по завершении ") || strings.Contains(source, " вслед за ") {
		return false
	}
	for _, s := range []string{" начнут после ", " начнется после ", " начнётся после ", " приступят после ", " стартует после "} {
		if strings.Contains(normal(d.Title+" "+d.Body), s) {
			return true
		}
	}
	return false
}

func repairInput(m Material, a Raw) (obj, int) {
	return repairPlan(m, a, false)
}

func repairPlan(m Material, a Raw, v3 bool) (obj, int) {
	plan, idx, _ := currentRepair(m, a, v3)
	return plan, idx
}

// Only an exact, unique whole fragment can replace a misplaced single
// reference. Keep the original answer digest in the durable repair intent.
func currentRepair(m Material, a Raw, v3 bool) (obj, int, Raw) {
	plan, idx := versionedRepairPlan(m, a, v3, true)
	if !v3 || a.Links == nil || len(a.Segments) > 3 {
		return plan, idx, a
	}
	_, failure := projectCurrent(m, a, true)
	if failure == quoteErr {
		if proposal, pos, candidate := numericReference(m, a); proposal != nil {
			return proposal, pos, candidate
		}
	}
	if failure == nil || failure.Error() != "NEWS_RU_SENTENCE_COPIED" {
		return plan, idx, a
	}
	b, _ := positionalLinks(a, true)
	parts, err := numberedSource(m.Text, false)
	if err != nil || len(b.Links) != len(b.Segments) {
		return plan, idx, a
	}
	b.Segments = slices.Clone(b.Segments)
	b.Links = slices.Clone(b.Links)
	changed := false
	for i, seg := range b.Segments {
		if len(b.Links[i]) != 1 || b.Links[i][0] != seg.EvidenceID ||
			parts[strconv.Itoa(seg.EvidenceID)] == "" || strings.Count(m.Text, seg.Text) != 1 {
			continue
		}
		for id := 1; id <= len(parts); id++ {
			if id != seg.EvidenceID && strings.TrimSpace(parts[strconv.Itoa(id)]) == seg.Text {
				b.Links[i] = []int{id}
				b.Segments[i].EvidenceID = id
				changed = true
				break
			}
		}
	}
	if changed {
		next, pos := versionedRepairPlan(m, b, true, true)
		if next["failure"] == groupCopied || next["failure"] == "NEWS_RU_SENTENCE_COPIED" {
			next["previous_sha256"] = sha(canon(a))
			return next, pos, b
		}
	}
	return plan, idx, a
}

func versionedRepairPlan(m Material, a Raw, v3, batch bool) (obj, int) {
	if a.Links != nil {
		_, failure := projectCurrent(m, a, v3)
		if failure == nil || (failure != quoteErr && failure.Error() != "NEWS_RU_SENTENCE_COPIED" && failure.Error() != "NEWS_RU_QUALIFIER_CHANGED") {
			return nil, -1
		}
		parts, err := numberedSource(m.Text, false)
		if err != nil {
			return nil, -1
		}
		previous := sha(canon(a))
		a, grouped := positionalLinks(a, v3)
		// A missing row invalidates the shape before per-sentence checks.
		// Request links only, within the same single repair budget.
		if v3 && batch && failure == quoteErr && len(a.Segments) <= 3 &&
			len(a.Links) > 0 && len(a.Links)+1 == len(a.Segments) {
			return obj{"failure": linkConflict, "fragments": parts, "segments": a.Segments, "evidence_ids": a.Links, "previous_sha256": previous}, len(a.Links)
		}
		if (grouped || v3 && batch) && failure.Error() == "NEWS_RU_SENTENCE_COPIED" {
			var refs []Support
			var copies []Segment
			var positions []int
			for i, s := range a.Segments {
				q, err := linkedEvidence(m, a, parts, i)
				if err != nil {
					if grouped {
						return nil, -1
					}
					refs = nil
					break
				}
				if normal(s.Text) == normal(q) {
					refs = append(refs, Support{s.EvidenceID, q})
					copies = append(copies, s)
					positions = append(positions, i)
				}
			}
			if len(refs) >= 2 && (batch || len(refs) == len(a.Segments)) {
				input := obj{"failure": groupCopied, "support": refs, "segments": copies, "previous_sha256": previous}
				if len(refs) != len(a.Segments) {
					input["positions"] = positions
				}
				return input, len(a.Segments) + 1
			}
		}
		var body []string
		for i, s := range a.Segments {
			body = append(body, s.Text)
			refs, err := linkedParts(a, parts, i)
			if err != nil {
				if v3 && failure == quoteErr && len(a.Links) == len(a.Segments) && len(a.Links[i]) > 0 && a.Links[i][0] != s.EvidenceID {
					return obj{"failure": linkConflict, "fragments": parts, "segments": a.Segments, "evidence_ids": a.Links, "previous_sha256": previous}, i
				}
				return nil, -1
			}
			q, err := linkedEvidence(m, a, parts, i)
			if err != nil || (v3 && !signedValuesMatch(s.Text, q)) || modeEvidence(s.Text, q) != nil || strings.Contains(normal(m.Text), normal(s.Text)) || (partial.MatchString(strings.ToLower(q)) && !partial.MatchString(strings.ToLower(s.Text))) {
				return obj{"failure": failure.Error(), "support": refs, "sentence": s, "original": m.Text, "previous_sha256": previous}, i
			}
		}
		// Последний индекс за пределами предложений обозначает только заголовок.
		text := strings.Join(body, "\n\n")
		if failure == quoteErr && (!factNumbers(a.Title, text) || (v3 && !signedValuesMatch(a.Title, text))) {
			return obj{"failure": titleNumberMissing, "title": a.Title, "segments": a.Segments, "previous_sha256": previous}, len(a.Segments)
		}
		return nil, -1
	}
	if _, err := Project(m, a); err == nil || err.Error() != "NEWS_RU_SENTENCE_COPIED" {
		return nil, -1
	}
	parts, err := Numbered(m.Text)
	if err != nil {
		return nil, -1
	}
	idx := -1
	for n, s := range a.Segments {
		if strings.Contains(normal(m.Text), normal(s.Text)) {
			if idx >= 0 {
				return nil, -1
			}
			idx = n
		}
	}
	if idx < 0 {
		return nil, -1
	}
	return obj{"original": m.Text, "fragments": parts, "sentence": a.Segments[idx], "previous_sha256": sha(canon(a))}, idx
}
func applyRepair(m Material, a Raw, raw []byte) (Raw, bool) {
	return repairResult(m, a, raw, false)
}

func repairResult(m Material, a Raw, raw []byte, v3 bool) (Raw, bool) {
	plan, _, aligned := currentRepair(m, a, v3)
	if plan["confirm_numeric_link"] == true {
		return confirmNumericLink(m, aligned, raw)
	}
	return versionedRepairResult(m, aligned, raw, v3, true)
}

func versionedRepairResult(m Material, a Raw, raw []byte, v3, batch bool) (Raw, bool) {
	input, idx := versionedRepairPlan(m, a, v3, batch)
	if v3 && input["failure"] == linkConflict {
		var reply struct {
			Links [][]int `json:"evidence_ids"`
		}
		if !strictObject(raw, &reply) || len(reply.Links) != len(a.Segments) {
			return Raw{}, false
		}
		parts, err := numberedSource(m.Text, false)
		if err != nil {
			return Raw{}, false
		}
		old := a.Links
		a.Segments = append([]Segment(nil), a.Segments...)
		a.Links = reply.Links
		for i, row := range a.Links {
			if len(row) == 0 {
				return Raw{}, false
			}
			if i >= len(old) {
				if row[0] != a.Segments[i].EvidenceID {
					return Raw{}, false
				}
			} else if len(old[i]) == 0 || (old[i][0] == a.Segments[i].EvidenceID && !slices.Equal(row, old[i])) {
				return Raw{}, false
			}
			a.Segments[i].EvidenceID = row[0]
			if _, err := linkedParts(a, parts, i); err != nil {
				return Raw{}, false
			}
		}
		return a, true
	}
	if v3 && idx == len(a.Segments)+1 {
		var response struct {
			Texts []string `json:"texts"`
		}
		positions, ok := input["positions"].([]int)
		if !ok {
			for i := range a.Segments {
				positions = append(positions, i)
			}
		}
		if !strictObject(raw, &response) || len(response.Texts) != len(positions) {
			return Raw{}, false
		}
		a.Segments = append([]Segment(nil), a.Segments...)
		for i, s := range response.Texts {
			if strings.TrimSpace(s) == "" || strings.ContainsAny(s, "\r\n") {
				return Raw{}, false
			}
			a.Segments[positions[i]].Text = s
		}
		return a, true
	}
	var replacement struct {
		Text string `json:"text"`
	}
	if idx < 0 || !strictObject(raw, &replacement) || strings.TrimSpace(replacement.Text) == "" {
		return Raw{}, false
	}
	if idx == len(a.Segments) {
		if strings.ContainsAny(replacement.Text, "\r\n") || decimal.MatchString(replacement.Text) {
			return Raw{}, false
		}
		a.Title = strings.TrimSpace(replacement.Text)
		return a, true
	}
	a.Segments = append([]Segment(nil), a.Segments...)
	a.Segments[idx].Text = replacement.Text
	return a, true
}
