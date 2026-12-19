package prepare

import (
	"context"
	"database/sql"
	_ "embed"
	"encoding/json"
	"regexp"
	"slices"
	"strings"
	"time"
)

//go:embed grants.json
var grantContract []byte

type dbGrants struct {
	Tables, Sequences map[string][]string
	Columns           map[string]map[string][]string
}
type layoutContract struct {
	Identity, Privileges, Grants, Guard string
	Count                               int
	Columns                             []string
	News, Hub                           dbGrants
}

func sameGrants(a, b []string) bool {
	a = slices.Clone(a)
	b = slices.Clone(b)
	slices.Sort(a)
	slices.Sort(b)
	return slices.Equal(a, b)
}
func (c layoutContract) checkGrants(ctx context.Context, db *sql.DB, schema, role string, want dbGrants) error {
	rows, e := db.QueryContext(ctx, "SELECT g.relname,g.relkind,g.attname,to_json(g.r),to_json(g.c) FROM ("+c.Grants+") AS g(relname,relkind,attname,r,c)", schema, role)
	if e != nil {
		return e
	}
	defer rows.Close()
	seen := map[[2]string]bool{}
	seq := map[string]bool{}
	for rows.Next() {
		var name, kind string
		var col sql.NullString
		var a, b []byte
		var table, columns []string
		if rows.Scan(&name, &kind, &col, &a, &b) != nil || json.Unmarshal(a, &table) != nil || json.Unmarshal(b, &columns) != nil {
			return ErrScope
		}
		rights := want.Tables[name]
		var fields []string
		if kind == "S" {
			seq[name] = true
			rights = want.Sequences[name]
		} else {
			if kind == "r" || kind == "p" {
				seen[[2]string{name, ""}] = true
			}
			if col.Valid {
				seen[[2]string{name, col.String}] = true
				fields = slices.Clone(want.Columns[name][col.String])
				for _, p := range rights {
					if slices.Contains(c.Columns, p) && !slices.Contains(fields, p) {
						fields = append(fields, p)
					}
				}
			}
		}
		if !sameGrants(rights, table) || !sameGrants(fields, columns) {
			return ErrScope
		}
	}
	if e = rows.Err(); e != nil {
		return e
	}
	for n := range want.Tables {
		if !seen[[2]string{n, ""}] {
			return ErrScope
		}
	}
	for n, cols := range want.Columns {
		for k := range cols {
			if !seen[[2]string{n, k}] {
				return ErrScope
			}
		}
	}
	for n := range want.Sequences {
		if !seq[n] {
			return ErrScope
		}
	}
	return nil
}

var instanceName = regexp.MustCompile("^[a-z][a-z0-9-]{2,47}$")

type identity struct {
	Name    string
	OID     int64
	Host    string
	Port    int
	Started time.Time
}

func (c PreparationCycle) CheckLayout(ctx context.Context) error {
	var q layoutContract
	if !instanceName.MatchString(c.Instance) || c.Control == nil || c.Events == nil || c.Hub == nil || json.Unmarshal(grantContract, &q) != nil || q.Count < 1 {
		return ErrScope
	}
	suffix := strings.ReplaceAll(c.Instance, "-", "_")
	expected := suffix + "_editorial"
	var ok bool
	e := c.Control.QueryRowContext(ctx, `SELECT session_user=current_user AND current_user::text=$1 AND editorial_control.current_instance_id()=$2 AND current_database()<>$3 AND current_setting('transaction_read_only')='on' AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls) FROM pg_catalog.pg_roles WHERE rolname=current_user`, "metrics_"+suffix, c.Instance, expected).Scan(&ok)
	if e != nil || !ok {
		return ErrScope
	}
	var original identity
	for i, v := range []struct {
		db                  *sql.DB
		schema, other, role string
		want                dbGrants
	}{{c.Events, "editorial_news", "public", "nrt_" + suffix, q.News}, {c.Hub, "public", "editorial_news", "news_prep_" + suffix, q.Hub}} {
		var id identity
		var session, user string
		if v.db.QueryRowContext(ctx, q.Identity).Scan(&id.Name, &id.OID, &id.Host, &id.Port, &id.Started, &session, &user) != nil || id.Name != expected || session != v.role || user != v.role || i > 0 && id != original {
			return ErrScope
		}
		original = id
		if e = c.Events.QueryRowContext(ctx, q.Privileges, v.schema, v.other, v.role).Scan(&ok); e != nil || !ok {
			return ErrScope
		}
		if e = q.checkGrants(ctx, c.Events, v.schema, v.role, v.want); e != nil {
			return e
		}
	}
	var role string
	var same, limited, alone bool
	var count int
	if c.Hub.QueryRowContext(ctx, q.Guard).Scan(&same, &role, &limited, &alone, &count) != nil || !same || role != "news_prep_"+suffix || !limited || !alone || count != q.Count {
		return ErrScope
	}
	return nil
}
