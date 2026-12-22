package renewal

import "testing"

func TestRestorePayload(t *testing.T) {
	const cp = "news-vm113-123456789abc"
	plan := document{"instance_id": instance, "archive_directory": "/srv/news-ru-checkpoint-archive/" + cp}
	w := []any{}
	state := document{}
	for _, id := range []string{"1", "2", "3", "4", "5", "6", "7"} {
		w = append(w, document{"container_id": id, "service": "worker" + id})
		state[id] = document{"running": true}
	}
	engines := document{"postgres": document{"news": "db"}, "redis_image": "r", "search_image": "s"}
	mods := document{"file": "pinned"}
	pins := restorePins{digest(canonical(engines)), digest(canonical(mods))}
	p := document{"checkpoint": cp, "postgres": engines["postgres"], "redis_image": "r", "search_image": "s", "modules": mods, "archive_uuid": "uuid", "dry": document{"archive_uuid": "uuid"}, "capture": document{"plan": plan, "independent_writer_roster": []any{document{"project": "test", "writers": w}}}}
	r := document{"plan_sha": digest(canonical(plan)), "capture_sha256": digest(nil), "capture_state": "captured_unsigned", "outcome": "captured", "writers": 7, "components": 14, "quiescence_checks": 28, "writer_readback": state}
	check := func() ([]byte, error) { return restorePayload(p, decode(canonical(r)), digest(nil), "uuid", pins) }
	raw, e := check()
	if e != nil || len(decode(raw)) != 8 || decode(raw)["archive"] != plan["archive_directory"] {
		t.Fatal(e)
	}
	for _, x := range []struct {
		d document
		k string
		v any
	}{
		{p, "archive_uuid", "other"}, {p, "redis_image", "other"}, {mods, "file", "changed"}, {p, "postgres", nil}, {r, "capture_sha256", "other"}, {r, "quiescence_checks", 27}, {r, "writer_readback", nil}, {state, "1", document{"running": false}}, {plan, "archive_directory", "/tmp"},
	} {
		old := x.d[x.k]
		x.d[x.k] = x.v
		if b, e := check(); b != nil || e == nil {
			t.Error(x.k)
		}
		x.d[x.k] = old
	}
}
