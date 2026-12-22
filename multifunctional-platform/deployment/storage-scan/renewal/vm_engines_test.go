package renewal

import (
	"bytes"
	"maps"
	"testing"
)

func TestVMEngines(t *testing.T) {
	ids := map[string]string{}
	engines := map[string]LiveEngine{}
	var rows []document
	for _, group := range []string{"news", "control", "postiz", "redis", "elastic-repo"} {
		id := digest([]byte(group))
		ids[group] = id
		engine := LiveEngine{Image: "sha256:" + digest([]byte("image-"+group))}
		if group == "redis" || group == "elastic-repo" {
			rows = append(rows, document{"component_id": group, "container_id": id})
		} else {
			engine.Admin = "_admin1"
			rows = append(rows, document{"component_id": group + "-roles", "container_id": id})
			if group == "postiz" {
				rows = append(rows, document{"component_id": "postiz-1", "container_id": id, "database": "events"})
			}
			rows = append(rows, document{"component_id": group + "-0", "container_id": id, "database": group})
		}
		engines[group] = engine
	}
	rows = append(rows, document{"component_id": "logs"})
	base := func() []byte { return canonical(document{"plan": document{"components": rows}}) }
	got, err := EngineIDs(base())
	if err != nil || !maps.Equal(got, ids) {
		t.Fatal(got, err)
	}
	expected := func() []byte {
		pg := document{}
		for group, databases := range map[string][]string{"news": {"news"}, "control": {"control"}, "postiz": {"postiz", "events"}} {
			pg[group] = document{"image": engines[group].Image, "admin": engines[group].Admin, "databases": databases}
		}
		return canonical(document{"postgres": pg, "redis_image": engines["redis"].Image, "search_image": engines["elastic-repo"].Image})
	}
	want := expected()
	pin := digest(want)
	if data, e := engineBundle(base(), engines, pin); e != nil || !bytes.Equal(data, want) {
		t.Fatal(e)
	}
	if _, e := EngineBundle(base(), engines); e == nil {
		t.Fatal("synthetic pin accepted")
	}
	for _, tc := range []struct {
		i     int
		key   string
		value any
	}{
		{0, "container_id", ids["control"]}, {5, "container_id", ids["news"]}, {7, "container_id", "short"}, {8, "container_id", []any{}},
		{1, "database", "postgres"}, {3, "database", "bad-name"}, {5, "database", "postiz"}, {6, "database", false},
		{4, "component_id", "missing"}, {9, "component_id", "redis"},
	} {
		row := rows[tc.i]
		prior := row[tc.key]
		row[tc.key] = tc.value
		if _, e := EngineIDs(base()); e == nil {
			t.Fatal(tc)
		}
		row[tc.key] = prior
	}
	for _, group := range []string{"redis", "elastic-repo", "news", "control", "postiz"} {
		prior := engines[group]
		bad := prior
		bad.Image = "sha256:wrong"
		engines[group] = bad
		if _, e := engineBundle(base(), engines, digest(expected())); e == nil {
			t.Fatal(group)
		}
		bad = prior
		bad.Image = "sha256:" + digest(nil)
		engines[group] = bad
		if _, e := engineBundle(base(), engines, pin); e == nil {
			t.Fatal(group)
		}
		engines[group] = prior
	}
	engines["news"] = LiveEngine{Image: engines["news"].Image, Admin: "bad-name"}
	if _, e := engineBundle(base(), engines, digest(expected())); e == nil {
		t.Fatal("admin")
	}
}
