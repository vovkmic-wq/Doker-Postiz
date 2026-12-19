package prepare

import (
	"encoding/json"
	"io"
	"os"
	"testing"
)

func TestSettingsNullScope(t *testing.T) {
	raw := []byte(`{"sources":[{"access_ref":null,"external_chat_id":null,"extraction_profile":null}]}`)
	if settingsObject(raw, "sources") == nil || settingsObject(raw, "app") != nil || parseDoc(raw) != nil || policyDocument(raw) != nil {
		t.Fatal("scope")
	}
	for _, bad := range []string{`{"sources":[{"verified":null}]}`, `{"sources":[{"access_ref":null,"access_ref":"other"}]}`, `{"sources":[{"rights":{"access_ref":null}}]}`} {
		if settingsObject([]byte(bad), "sources") != nil {
			t.Fatal("invalid source")
		}
	}
}
func TestSettingsStream(t *testing.T) {
	if os.Getenv("NEWS_GO_SETTINGS_STREAM") != "1" {
		t.Skip("requires validated deployment settings")
	}
	var v struct {
		App, Topic, Sources []byte
		AppPin, ConfigPin   string
	}
	if json.NewDecoder(io.LimitReader(os.Stdin, 25<<20)).Decode(&v) != nil {
		t.Fatal("stream")
	}
	cfg, e := DecodeSettings(v.App, v.Topic, v.Sources, v.AppPin, v.ConfigPin)
	if e != nil {
		t.Fatal(e)
	}
	t.Log("verified", len(cfg.Sources), cfg.WindowDays, cfg.ConfigID)
	if _, e = DecodeSettings(append(v.App, ' '), v.Topic, v.Sources, v.AppPin, v.ConfigPin); e == nil {
		t.Fatal("modified app")
	}
	if _, e = DecodeSettings(v.App, v.Topic, v.Sources, v.AppPin, sha(v.Topic)); e == nil {
		t.Fatal("modified config pin")
	}
}
