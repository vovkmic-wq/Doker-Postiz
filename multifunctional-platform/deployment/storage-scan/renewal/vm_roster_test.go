package renewal

import (
	"bytes"
	"testing"
)

func TestVMRoster(t *testing.T) {
	readback := document{}
	var want []any
	var a, b []any
	for _, id := range []string{"1", "2", "3", "4", "5", "6", "7"} {
		project, dest := "a", &a
		if id > "3" {
			project, dest = "b", &b
		}
		service := "svc" + id
		readback[id] = document{"running": true}
		*dest = append([]any{document{"service": service, "container_id": id, "image_id": "image", "network_mode": "internal", "project": "original"}}, *dest...)
		want = append(want, document{"project": project, "service": service, "container_id": id, "image_id": "image", "network_mode": "internal"})
	}
	groups := []any{document{"project": "b", "writers": b}, document{"project": "a", "writers": a}}
	before := canonical(groups)
	got, e := vmRoster(groups, readback)
	if e != nil || !bytes.Equal(got, canonical(want)) || !bytes.Equal(before, canonical(groups)) {
		t.Fatalf("roster %s: %v", got, e)
	}

	reject := func() {
		t.Helper()
		if data, e := vmRoster(groups, readback); e == nil || data != nil {
			t.Fatal("invalid roster accepted")
		}
	}
	readback["extra"] = document{"running": true}
	reject()
	delete(readback, "1")
	reject()
	delete(readback, "extra")
	reject()
	for _, v := range []any{nil, []any{}, document{}, document{"running": false}, document{"running": "true"}, document{"running": 1}} {
		readback["1"] = v
		reject()
	}
	readback["1"] = document{"running": true}
	for _, tc := range []struct {
		d document
		k string
		v any
	}{
		{object(a[0]), "container_id", "1"},
		{object(a[0]), "container_id", []any{}},
		{object(a[0]), "service", document{}},
		{object(a[0]), "service", ""},
		{object(groups[0]), "project", []any{}},
		{object(groups[0]), "writers", document{}},
		{object(groups[0]), "writers", b[:3]},
		{object(groups[0]), "writers", append(b, nil)},
		{object(groups[0]), "writers", []any{nil, b[1], b[2], b[3]}},
	} {
		old := tc.d[tc.k]
		tc.d[tc.k] = tc.v
		reject()
		tc.d[tc.k] = old
	}
	groups[0] = false
	reject()
}
