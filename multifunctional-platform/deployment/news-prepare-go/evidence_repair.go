package prepare

import (
	_ "embed"
	"strings"
)

//go:embed prompts/copy_repair.md
var repairPrompt string

func repairInstruction() string { return strings.TrimSpace(repairPrompt) }
func validRepairPrompt() bool {
	return sha([]byte(repairInstruction())) == "dc5382b9e0e8ab3e6a38d295f69f6fb6fdf491179cf0f14ca371c4c5a5582cd7"
}

// A plan alone does not establish a dependency between two events.
func unsupportedSequence(m Material, d Draft) bool {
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
	_, idx := repairInput(m, a)
	var replacement struct {
		Text string `json:"text"`
	}
	if idx < 0 || !strictObject(raw, &replacement) || strings.TrimSpace(replacement.Text) == "" {
		return Raw{}, false
	}
	a.Segments = append([]Segment(nil), a.Segments...)
	a.Segments[idx].Text = replacement.Text
	return a, true
}
