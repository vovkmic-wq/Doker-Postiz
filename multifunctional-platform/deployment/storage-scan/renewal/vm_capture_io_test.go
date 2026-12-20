package renewal

import (
	"bytes"
	"strings"
	"testing"
)

func TestCaptureRequest(t *testing.T) {
	const cp = "news-vm113-123456789abc"
	const guest = "fixture\n"
	plan := document{"instance_id": instance, "checkpoint_id": cp, "archive_directory": "/srv/news-ru-checkpoint-archive/" + cp}
	capture := document{"plan": plan}
	p := document{"checkpoint": cp, "guest": guest, "capture": capture}
	hash := digest([]byte(guest))
	if got, e := capturePayload(p, hash); e != nil || !bytes.Equal(got, canonical([]any{guest, capture})) {
		t.Fatal(e)
	}
	if _, e := CaptureRequest(nil, canonical(p), 164, digest(nil)); e == nil {
		t.Fatal("missing gate")
	}
	if _, e := capturePayload(p, captureGuestHash); e == nil {
		t.Fatal("fixture accepted under production pin")
	}
	for _, key := range []string{"instance_id", "checkpoint_id", "archive_directory"} {
		old := plan[key]
		plan[key] = []any{}
		if _, e := capturePayload(p, hash); e == nil {
			t.Fatal(key)
		}
		plan[key] = old
	}
	p["guest"] = "fixture"
	if _, e := capturePayload(p, hash); e == nil {
		t.Fatal("guest bytes changed")
	}
}

func TestCaptureResult(t *testing.T) {
	const raw = `{ "mode": "capture", "outcome": "captured", "capture_state": "captured_unsigned", "writers": 7, "components": 14, "quiescence_checks": 28, "info":[{"id":9007199254740993}, [], null] }`
	const want = `{"capture_state":"captured_unsigned","components":14,"info":[{"id":9007199254740993},[],null],"mode":"capture","outcome":"captured","quiescence_checks":28,"writers":7}`
	if got, e := CaptureResult([]byte(raw + "\n")); e != nil || string(got) != want {
		t.Fatalf("%s %v", got, e)
	}
	for _, bad := range []string{raw + " {}", raw + " trailing", raw[:len(raw)-2], `{"mode":"capture",` + raw[1:], `[]`, `null`, `{"x":[1,]}`, strings.Replace(raw, `"id":`, `"\u0069d":null,"id":`, 1), strings.Replace(raw, "info", "\xff", 1)} {
		if _, e := CaptureResult([]byte(bad)); e == nil {
			t.Fatal("malformed accepted")
		}
	}
	for _, pair := range [][2]string{{"capture", "dry"}, {"captured", "failed"}, {"captured_unsigned", "other"}, {"7", "true"}, {"14", "14.0"}, {"28", "27"}} {
		if _, e := CaptureResult([]byte(strings.Replace(raw, pair[0], pair[1], 1))); e == nil {
			t.Fatal(pair)
		}
	}
}
