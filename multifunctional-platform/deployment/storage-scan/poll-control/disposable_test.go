package main

import (
	"context"
	"github.com/jackc/pgx/v5"
	"os"
	"slices"
	"strings"
	"testing"
)

type simulatedPipe struct {
	lines     []string
	fail      string
	hook      func(string)
	untouched bool
}

func (p *simulatedPipe) send(line string) error {
	p.lines = append(p.lines, line)
	if p.hook != nil {
		p.hook(line)
	}
	return nil
}
func (p *simulatedPipe) receive() (string, error) {
	line := "WRITERS_STOPPED"
	if p.lines[len(p.lines)-1] == "RELEASED" {
		line = "WRITERS_RESTORED"
	} else if p.untouched {
		line = "WRITERS_UNTOUCHED"
	}
	if line == p.fail {
		return "", conflict
	}
	return line, nil
}

func TestDisposablePG(t *testing.T) {
	if os.Getenv("NEWS_CONTROL_DISPOSABLE") != "1" {
		t.Skip("requires disposable PG")
	}
	ctx := context.Background()
	must := func(e error) {
		t.Helper()
		if e != nil {
			t.Fatal(e)
		}
	}
	cfg, e := pgx.ParseConfig("host=/var/run/postgresql user=postgres dbname=test_control sslmode=disable")
	must(e)
	c, e := pgx.ConnectConfig(ctx, cfg)
	must(e)
	defer closeDB(c)
	exec := func(q string, args ...any) { _, e := c.Exec(ctx, q, args...); must(e) }
	// Only the fixture connection owns the schema. RLS uses session_user,
	// so a SET ROLE on a postgres connection would not exercise the boundary.
	exec(`CREATE ROLE test_poll_control LOGIN NOSUPERUSER NOBYPASSRLS;
	  GRANT SELECT ON editorial_control.instances, editorial_control.profile_revisions,
	    editorial_control.source_poll_leases, editorial_control.source_poll_pause_requests TO test_poll_control;
	  GRANT UPDATE(instance_id) ON editorial_control.instances TO test_poll_control;
	  GRANT SELECT, INSERT ON editorial_control.profile_activation_events TO test_poll_control;
	  GRANT SELECT, INSERT, UPDATE ON editorial_control.profile_activation_state TO test_poll_control;
	  GRANT EXECUTE ON FUNCTION editorial_control.request_source_poll_pause(uuid,uuid,text,text,bigint,text),
	    editorial_control.complete_source_poll_pause(uuid,uuid,text,bigint) TO test_poll_control`)
	exec("insert into editorial_control.api_role_instances(role_name,instance_id) values('test_poll_control',$1)", instance)
	scoped := cfg.Copy()
	scoped.User = "test_poll_control"
	db := control{scoped, planTestRevision}
	probe, e := db.connect(ctx)
	must(e)
	defer closeDB(probe)
	var restricted bool
	must(probe.QueryRow(ctx, `SELECT session_user='test_poll_control' AND current_user=session_user
	  AND editorial_control.current_instance_id()=$1
	  AND row_security_active('editorial_control.profile_activation_state')
	  AND NOT has_table_privilege('editorial_control.source_poll_pause_requests','INSERT,UPDATE,DELETE')
	  AND NOT has_table_privilege('editorial_control.source_poll_leases','INSERT,UPDATE,DELETE')
	  AND NOT has_table_privilege('editorial_control.profile_activation_events','UPDATE,DELETE')
	  AND NOT has_table_privilege('editorial_control.api_role_instances','SELECT,INSERT,UPDATE,DELETE')`, instance).Scan(&restricted))
	if !restricted {
		t.Fatal("control role is not scoped")
	}
	exec("insert into editorial_control.instances(instance_id,profile_id,current_revision) values($1,'news',$2)", instance, planTestRevision)
	exec("insert into editorial_control.profile_revisions(instance_id,revision,config,actor,command_id) values($1,$2,$3::jsonb,'fixture',gen_random_uuid())", instance, planTestRevision, planJSON(planFixture()))
	ids := []string{"source-one", "source-two"}
	must(db.apply(ctx, 0, planTestCommand, "polling", ids))
	exec("insert into editorial_control.source_poll_leases(instance_id,poll_id,source_id,activation_revision,profile_revision,state) values($1,gen_random_uuid(),'source-one',1,$2,'active')", instance, planTestRevision)
	identity := strings.Repeat("a", 64)
	pipe := &simulatedPipe{}
	pipe.hook = func(line string) {
		var free bool
		must(c.QueryRow(ctx, "select pg_try_advisory_xact_lock(hashtextextended($1,0))", instance).Scan(&free))
		if free == strings.HasPrefix(line, "PAUSED") {
			t.Fatalf("lock mismatch %s", line)
		}
	}
	drained := 0
	must(barrier(db, pipe, identity, func() {
		drained++
		if drained > 1 {
			t.Fatal("not drained")
		}
		a, e := db.snapshot(ctx)
		must(e)
		if a.Pending == "" || a.Active != 1 {
			t.Fatal("in-flight guard")
		}
		exec("update editorial_control.source_poll_leases set state='committed',outcome='success',completed_at=now() where state='active'")
	}))
	if drained != 1 || !slices.Equal(pipe.lines, []string{"PAUSED 2", "RELEASED", "RESUMED 2 3"}) {
		t.Fatal(pipe.lines)
	}
	must(db.apply(ctx, 2, commandID(identity, 1, "resume"), "polling", ids))
	if db.apply(ctx, 2, commandID(identity, 1, "resume"), "polling", ids[:1]) == nil {
		t.Fatal("command reused")
	}
	for _, fail := range []string{"WRITERS_STOPPED", "WRITERS_RESTORED"} {
		p := &simulatedPipe{fail: fail}
		if barrier(db, p, identity, func() { t.Fatal("unexpected drain") }) == nil {
			t.Fatal("EOF accepted")
		}
		a, e := db.snapshot(ctx)
		must(e)
		if a.State != "paused" || len(a.IDs) != 0 || a.Actor != actor {
			t.Fatal("resumed without confirmed recovery")
		}
		// Isolated fixture simulates explicit reconciliation after the failure.
		must(db.apply(ctx, a.Revision, commandID(identity, a.Revision-1, "resume"), "polling", ids))
	}
	untouched := &simulatedPipe{untouched: true, hook: pipe.hook}
	must(barrierAt(db, untouched, identity, func() { t.Fatal("unexpected drain") }, 7))
	current, e := db.snapshot(ctx)
	must(e)
	if !slices.Equal(untouched.lines, []string{"PAUSED 8", "RESUMED 2 9"}) || !current.usable() || current.Revision != 9 || !slices.Equal(ids, current.IDs) || current.Command != commandID(identity, 7, "resume") {
		t.Fatal("cancellation failed", untouched.lines)
	}
	must(db.apply(ctx, 9, commandID(identity, 9, "manual"), "paused", []string{}))
	if barrier(db, pipe, identity, func() {}) == nil {
		t.Fatal("manual pause ignored")
	}
	a, e := db.snapshot(ctx)
	must(e)
	if a.Revision != 10 || a.State != "paused" {
		t.Fatal("manual pause changed")
	}
}
