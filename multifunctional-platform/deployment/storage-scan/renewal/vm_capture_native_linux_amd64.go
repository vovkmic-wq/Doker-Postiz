package renewal

import (
	"bytes"
	"context"
	"encoding/json"
	"os"
	"regexp"
	"strings"
)

type nativeCapture struct {
	plan, binding document
	pins          []PGQuietPin
	groups        []any
	steps         map[string]captureStep
}

// The signed-off guest is a hash-pinned data source only. Never execute it
// or accept a system identifier discovered by probing a live server.
var guestPGPin = regexp.MustCompile(`\((hub|control|'news-ru-vm113-postiz-postiz-db-1'),'([a-z]+-0)','([a-z_0-9]+)','([a-z_0-9]+)','([0-9]+)'\)`)

func nativePlan(a document, guest []byte) (nativeCapture, error) {
	var c nativeCapture
	if digest(guest) != captureGuestHash {
		return c, invalidInputs
	}
	plan, b := object(a["plan"]), object(a["binding"])
	hash := digest(canonical(plan))
	if b["plan_sha256"] != hash || a["independent_plan_sha256"] != hash || b["checkpoint"] != plan["checkpoint_id"] || plan["maintenance_lock"] != "/srv/news-ru-checkpoint-archive/maintenance.lock" || !bytes.Equal(canonical(plan["projects"]), canonical(a["independent_writer_roster"])) {
		return c, badCapture
	}
	steps, e := captureSteps(plan)
	if e != nil {
		return c, e
	}
	c = nativeCapture{plan: plan, binding: b, steps: steps, groups: list(plan["projects"])}
	rows := map[string]document{}
	for _, v := range list(plan["components"]) {
		d := object(v)
		rows[dispatchText(d, "component_id")] = d
	}
	for _, m := range guestPGPin.FindAllStringSubmatch(string(guest), -1) {
		alias := strings.Trim(m[1], "'")
		switch alias {
		case "hub":
			alias = "news-ru-production-vm113-postgres-1"
		case "control":
			alias = "news-ru-vm113-control-profile-control-postgres-1"
		}
		d := rows[m[2]]
		if d["database"] != m[4] {
			return nativeCapture{}, invalidInputs
		}
		c.pins = append(c.pins, PGQuietPin{alias, dispatchText(d, "container_id"), m[3], m[4], m[5]})
	}
	if len(c.pins) != 3 {
		return nativeCapture{}, invalidInputs
	}
	return c, nil
}

func (c nativeCapture) states(ctx context.Context, s writerSupervisor) (document, error) {
	ws, e := fencePlan(c.groups)
	if e != nil {
		return nil, e
	}
	if e = s.host(); e != nil {
		return nil, e
	}
	if e = s.roster(ctx, ws, ""); e != nil {
		return nil, e
	}
	generations, e := s.inspect(ctx, ws)
	if e != nil {
		return nil, e
	}
	states := document{}
	for i, w := range ws {
		w.initial = generations[i]
		if w.initial.pid == 0 {
			return nil, writerChanged
		}
		if _, e = s.cgroup(w); e != nil {
			return nil, e
		}
		states[w.ID] = document{"running": true, "status": "running", "started_at": w.initial.started}
	}
	return states, nil
}

func (c nativeCapture) checkDB(ctx context.Context, run restoreDocker) error {
	for _, p := range c.pins {
		raw, e := run(ctx, nil, "inspect", "--format={{.Id}}", p.Alias)
		if e != nil || strings.TrimSpace(string(raw)) != p.ContainerID {
			return badBinding
		}
		out, e := run(ctx, nil, "exec", p.ContainerID, "psql", "--host=/var/run/postgresql", "-w", "-XAtq", "-v", "ON_ERROR_STOP=1", "-U", p.User, "-d", p.DB, "-c", "begin read only;select current_user,current_database(),(pg_control_system()).system_identifier::text;commit;")
		if e != nil || strings.TrimSpace(string(out)) != strings.Join([]string{p.User, p.DB, p.SystemIdentifier}, "|") {
			return badBinding
		}
	}
	return nil
}

// NativeDry is read-only. The caller supplies fresh resource and hold evidence.
func NativeDry(ctx context.Context, bound, guest []byte, uuid string, hold map[string]json.Token) ([]byte, error) {
	a := decode(bound)
	if a["mode"] != "dry" || uuid == "" || len(hold) < 9 {
		return nil, badCapture
	}
	c, e := nativePlan(a, guest)
	if e != nil {
		return nil, e
	}
	s := writerSupervisor{boot: dispatchText(c.binding, "boot_id"), run: localRestoreDocker, read: os.ReadFile}
	states, e := c.states(ctx, s)
	if e != nil {
		return nil, e
	}
	if e = c.checkDB(ctx, s.run); e != nil {
		return nil, e
	}
	if e = ctx.Err(); e != nil {
		return nil, e
	}
	return DryReport(canonical(document{"mode": "dry", "plan_sha": a["independent_plan_sha256"], "writers": len(states), "components": len(c.steps), "hold": hold, "storage": document{"maintenance_only": true, "policy_revision": 14, "reason_code": "VERIFIED_BACKUP_ONLY"}, "archive_uuid": uuid, "writer_states": states, "capture_performed": false}))
}
