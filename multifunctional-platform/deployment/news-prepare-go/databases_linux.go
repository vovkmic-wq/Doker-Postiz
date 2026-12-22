package prepare

import (
	"context"
	"database/sql"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/stdlib"
	"os"
	"strings"
	"time"
)

func (c *PreparationCycle) CloseDatabases() {
	for _, db := range []*sql.DB{c.Hub, c.Events, c.Control} {
		if db != nil {
			db.Close()
		}
	}
	c.Control, c.Events, c.Hub = nil, nil, nil
}
func (c *PreparationCycle) OpenDatabases(ctx context.Context, probe bool) error {
	if c.Control != nil || c.Events != nil || c.Hub != nil || os.Getenv("EDITORIAL_NEWS_PREPARE_DATABASE_LAYOUT") != "shared_instance" || os.Getenv("EDITORIAL_NEWS_TRANSLATION_MODE") != "none" || !instanceName.MatchString(c.Instance) {
		return ErrScope
	}
	for _, v := range []struct {
		env, path string
		dest      **sql.DB
	}{
		{"EDITORIAL_CONTROL_DSN_FILE", "/run/secrets/control_dsn", &c.Control}, {"EDITORIAL_NEWS_DSN_FILE", "/run/secrets/news_runtime_dsn", &c.Events}, {"EDITORIAL_HUB_DATABASE_URL_FILE", "/run/secrets/editorial_database_url", &c.Hub}} {
		if os.Getenv(v.env) != v.path {
			c.CloseDatabases()
			return ErrScope
		}
		raw, e := os.ReadFile(v.path)
		if e != nil || len(raw) == 0 || len(raw) > 8192 {
			c.CloseDatabases()
			return ErrScope
		}
		dsn := strings.TrimSpace(string(raw))
		if dsn == "" || strings.ContainsAny(dsn, "\r\n\x00") {
			c.CloseDatabases()
			return ErrScope
		}
		cfg, e := pgx.ParseConfig(strings.Replace(dsn, "postgresql+psycopg://", "postgresql://", 1))
		if e != nil || cfg.Password == "" || cfg.User == "" || cfg.Database == "" {
			c.CloseDatabases()
			return ErrScope
		}
		cfg.ConnectTimeout = 5 * time.Second
		if probe || v.dest == &c.Control {
			cfg.RuntimeParams["default_transaction_read_only"] = "on"
		}
		db := stdlib.OpenDB(*cfg)
		db.SetMaxOpenConns(5)
		*v.dest = db
	}
	if e := c.CheckLayout(ctx); e != nil {
		c.CloseDatabases()
		return e
	}
	return nil
}
