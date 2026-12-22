package prepare

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"syscall"
)

func (c *PreparationCycle) Configure(ctx context.Context) error {
	c.Root = os.Getenv("EDITORIAL_SETTINGS_ROOT")
	c.Runtime = "/srv/editorial/data/opencode-session"
	c.Base = os.Getenv("OPENCODE_BASE_URL")
	c.User = "opencode"
	c.Exclusions = os.Getenv("EDITORIAL_NEWS_PREPARE_EXCLUDED_SOURCE_IDS")
	if c.Root != "/srv/editorial" || c.Base != "http://news-prepare-opencode:4108" || os.Getenv("EDITORIAL_OPENCODE_TRANSPORT") != "service_dns" {
		return ErrScope
	}
	mode := os.Getenv("NEWS_GO_REVIEW_MODE")
	if reserved() && mode == "all" {
		return ErrScope
	}
	c.V3 = mode == selectiveV3
	switch mode {
	case selectiveMode, selectiveV3:
		c.Selective = true
	case "all":
		c.Selective = false
	default:
		return ErrScope
	}
	read := func(name string, max int64) []byte {
		path := filepath.Join(c.Root, name)
		st, e := os.Lstat(path)
		if e != nil || !st.Mode().IsRegular() || st.Size() > max {
			return nil
		}
		b, e := os.ReadFile(path)
		if e != nil {
			return nil
		}
		return b
	}
	var e error
	c.Settings, e = DecodeSettings(read("config/app.json", 1<<20), read("TOPIC.md", 1<<20), read("config/sources.json", 16<<20), os.Getenv("NEWS_GO_APP_SHA256"), os.Getenv("NEWS_GO_CONFIG_SHA256"))
	if e != nil {
		return e
	}
	raw := read("data/opencode-access/access.json", 8192)
	var access struct {
		Base     string `json:"base_url"`
		Password string
	}
	if !uniqueJSON(raw) || json.Unmarshal(raw, &access) != nil || access.Base != c.Base || access.Password == "" {
		return ErrScope
	}
	c.Password = access.Password
	for _, name := range []string{"claims", "data/opencode-requests"} {
		path := filepath.Join(c.Root, name)
		full, e := filepath.EvalSymlinks(path)
		if e != nil || full != path {
			return ErrScope
		}
		st, e := os.Stat(path)
		if e != nil || !st.IsDir() || st.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) || syscall.Access(path, 3) != nil {
			return ErrScope
		}
	}
	c.Authority, e = RuntimeAuthority()
	if e != nil {
		return e
	}
	pin, e := c.Authority.ActiveReady(ctx)
	if e != nil {
		return e
	}
	return c.Authority.WithReceipt(ctx, Task{Instance: c.Instance, Admission: pin}, func(json.RawMessage) error { return nil })
}
