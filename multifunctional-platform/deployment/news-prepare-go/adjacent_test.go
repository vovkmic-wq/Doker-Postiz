package prepare

import (
	"strings"
	"testing"
)

func TestAdjacentEvidenceHint(t *testing.T) {
	if !adjacentContext(map[string]string{"1": "у\u00a0д.", "2": "52"}) || !adjacentContext(map[string]string{"1": "Объекты.", "2": "Из них\u202f72% участков."}) || adjacentContext(map[string]string{"1": "Событие.", "2": "52 человека."}) {
		t.Fatal("address and share boundaries")
	}
	for _, text := range []string{"Сообщение об аварии у д. 52 поступило 20 декабря.", "Речь о землях области. В регионе именно на них приходится 72% участков."} {
		m := Material{ID: "archive", Text: text}
		parts, _ := Numbered(text)
		channel := obj{"geography": []string{"Петербург"}}
		old := draftContext(m, parts, regionalChannel(channel))
		old["news_ru_draft_budget"].(map[string]int)["max_segments"] = 3
		old["evidence_format"] = selectiveEvidenceFormat
		if sha(canon(old)) != sha(canon(priorAdjacentContext(m, parts, channel))) || sha(canon(old)) == sha(canon(selectiveDraftContext(m, parts, channel))) {
			t.Fatal("regional intent not reproducible")
		}
		in := selectiveDraftContext(m, parts, nil)
		hint := in["evidence_format"].(string)
		if !strings.Contains(hint, "номер") || !strings.Contains(hint, "долей") || !validEvidenceHint(hint) || validEvidenceHint(hint+"!") {
			t.Fatal("missing or unpinned adjacent evidence hint")
		}
		c := OpenCode{linked: true, v3: true, legacyDraft: "draft", numericEvidence: true}
		for _, h := range []string{hint, selectiveEvidenceFormat} {
			in["evidence_format"] = h
			prompt, e := c.renderRequest(Writer, "draft", canon(in))
			if e != nil || !strings.Contains(prompt, h) || !strings.Contains(prompt, `"2":`) {
				t.Fatal("model view", e)
			}
		}
	}
}
