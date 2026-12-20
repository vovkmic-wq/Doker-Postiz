package renewal

import (
	"bytes"
	"strings"
	"testing"
)

func TestDryReport(t *testing.T) {
	raw := `{ "mode": "dry", "writers": 7, "components": 14, "capture_performed": false, "hold": {"polling_rev": 9007199254740993} }`
	b, e := DryReport([]byte(raw))
	if e != nil || !bytes.Contains(b, []byte(`"polling_rev":9007199254740993`)) {
		t.Fatal(e)
	}
	for _, x := range []string{raw + raw, strings.Replace(raw, "dry", "capture", 1), strings.Replace(raw, "false", "true", 1), strings.Replace(raw, "14", "15", 1), strings.Replace(raw, "7,", `7,"writers":7,`, 1), strings.Replace(raw, "9007199254740993", `1,"polling_rev":2`, 1)} {
		if b, e := DryReport([]byte(x)); e == nil || b != nil {
			t.Fatal("invalid dry input")
		}
	}
	for _, preview := range []bool{false, true} {
		if b, e := DryRequest([]byte(`{"mode":"dry"}`), []byte("other"), preview); e == nil || b != nil {
			t.Fatal("untrusted guest")
		}
	}
}
