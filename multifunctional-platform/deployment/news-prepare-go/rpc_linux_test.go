package prepare

import (
	"os"
	"strings"
	"testing"
)

func TestRPCDirectory(t *testing.T) {
	for k, v := range map[string]string{"EDITORIAL_SETTINGS_ROOT": "/srv/editorial", "OPENCODE_BASE_URL": "http://news-prepare-opencode:4108", "EDITORIAL_OPENCODE_TRANSPORT": "service_dns"} {
		t.Setenv(k, v)
	}
	t.Setenv("NEWS_GO_REVIEW_MODE", "invalid")
	var c PreparationCycle
	if c.Configure(t.Context()) != ErrScope {
		t.Fatal("invalid review mode")
	}
	b, e := os.ReadFile("../e8/serve_news_opencode.py")
	if e != nil || c.Runtime != "/srv/editorial/data/opencode-session" || !strings.Contains(string(b), "SESSION_ROOT = Path(\""+c.Runtime+"\")") {
		t.Fatal("RPC session directory mismatch", c.Runtime)
	}
}
