package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"testing"
)

func checkLayoutGrants(t *testing.T, ctx context.Context, db *sql.DB) {
	var q layoutContract
	if json.Unmarshal(grantContract, &q) != nil || len(q.News.Columns) == 0 || len(q.Hub.Tables) == 0 || q.Count != 5 {
		t.Fatal("contract")
	}
	run := func(query string) {
		if _, e := db.ExecContext(ctx, query); e != nil {
			t.Fatal(e)
		}
	}
	run(`CREATE ROLE test_layout LOGIN NOINHERIT;CREATE SCHEMA test_acl;CREATE TABLE test_acl.items(id text,body text);
 CREATE SEQUENCE test_acl.sn;GRANT USAGE ON SCHEMA test_acl TO test_layout;
 GRANT SELECT,UPDATE(body) ON test_acl.items TO test_layout;GRANT USAGE ON SEQUENCE test_acl.sn TO test_layout`)
	want := dbGrants{Tables: map[string][]string{"items": {"SELECT"}}, Columns: map[string]map[string][]string{"items": {"body": {"UPDATE"}}}, Sequences: map[string][]string{"sn": {"USAGE"}}}
	check := func() error { return q.checkGrants(ctx, db, "test_acl", "test_layout", want) }
	if e := check(); e != nil {
		t.Fatal(e)
	}
	run("GRANT UPDATE(id) ON test_acl.items TO test_layout")
	if check() != ErrScope {
		t.Fatal("extra permission")
	}
	run("REVOKE UPDATE(id) ON test_acl.items FROM test_layout; REVOKE USAGE ON SEQUENCE test_acl.sn FROM test_layout")
	if check() != ErrScope {
		t.Fatal("missing permission")
	}
	run("DROP SCHEMA test_acl CASCADE;DROP ROLE test_layout")
}
