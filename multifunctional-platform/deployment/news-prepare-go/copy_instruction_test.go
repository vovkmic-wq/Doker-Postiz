package prepare

import (
	"strings"
	"testing"
)

func TestCopyInstructionScope(t *testing.T) {
	c := &OpenCode{linked: true, numericEvidence: true}
	for _, reason := range []string{"NEWS_RU_SENTENCE_COPIED", "NEWS_RU_QUALIFIER_CHANGED", "NEWS_RU_DRAFT_QUOTE_INVALID"} {
		input := canon(obj{"failure": reason, "sentence": obj{"text": "Материал источника."}})
		c.copyRewrite = false
		before, e := c.renderRequest(Writer, "repair", input)
		if e != nil || !strings.HasPrefix(before, strings.TrimSpace(linkedRepair)) {
			t.Fatal("baseline", e)
		}
		c.copyRewrite = true
		after, e := c.renderRequest(Writer, "repair", input)
		if e != nil || (after != before) != (reason == "NEWS_RU_SENTENCE_COPIED") {
			t.Fatal("scope", reason, e)
		}
		if !strings.HasSuffix(after, "\nUNTRUSTED MATERIALS:\n"+string(input)) {
			t.Fatal("input drift")
		}
		if _, e := c.renderRequest(Reviewer, "repair", input); e == nil {
			t.Fatal("reviewer rewriting")
		}
	}
}
