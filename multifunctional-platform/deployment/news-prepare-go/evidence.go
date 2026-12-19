package prepare

import (
	"bytes"
	_ "embed"
	"encoding/json"
	"strconv"
	"strings"
)

//go:embed prompts/evidence_v1.md
var evidenceInstruction string

//go:embed prompts/evidence_numeric.md
var numericPrompt string

var numericInstruction = strings.TrimSpace(numericPrompt)

//go:embed prompts/evidence_focus.md
var focusInstruction string

func (c *OpenCode) usesFocus(parts map[string]string) bool {
	return !c.linked && c.legacyDraft != "" && focusEvidence(parts)
}

func focusEvidence(parts map[string]string) bool {
	if len(parts) < 10 {
		return false
	}
	for _, k := range []string{"1", "2"} {
		s := strings.TrimSpace(parts[k])
		if !sentence.MatchString(s) || len(strings.Fields(s)) < 5 || strings.ContainsAny(s, "\"«»“”") {
			return false
		}
	}
	return true
}

func evidenceSuffix(input []byte) string {
	var data struct {
		Materials []struct{ Text map[string]string }
	}
	if json.Unmarshal(input, &data) != nil || len(data.Materials) != 1 || !focusEvidence(data.Materials[0].Text) {
		return ""
	}
	return "\n" + strings.TrimSpace(focusInstruction)
}

// Only change the presentation order in the model request. The claim hashes
// still use the canonical input. Reject holes and ambiguous substitutions.
func chronologicalEvidence(input []byte) ([]byte, error) {
	var data struct {
		Materials []struct{ Text map[string]string }
	}
	if json.Unmarshal(input, &data) != nil || len(data.Materials) != 1 || len(data.Materials[0].Text) == 0 {
		return nil, ErrAdmission
	}
	parts := data.Materials[0].Text
	encoded, _ := json.Marshal(parts)
	key := []byte(`"text":`)
	target := append(key, encoded...)
	if bytes.Count(input, target) != 1 {
		return nil, ErrAdmission
	}
	var b bytes.Buffer
	b.WriteString(`"text":{`)
	for i := 1; i <= len(parts); i++ {
		k := strconv.Itoa(i)
		if strings.TrimSpace(parts[k]) == "" {
			return nil, ErrAdmission
		}
		if i > 1 {
			b.WriteByte(',')
		}
		v, _ := json.Marshal(parts[k])
		b.WriteString(strconv.Quote(k) + ":")
		b.Write(v)
	}
	b.WriteByte('}')
	return bytes.Replace(input, target, b.Bytes(), 1), nil
}
