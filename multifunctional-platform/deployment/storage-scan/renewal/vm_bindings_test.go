package renewal

import (
	"strconv"
	"testing"
)

func TestPrepareInboxImageBinding(t *testing.T) {
	const old = "sha256:74023f41d47afdabb79d9cbae4d90a11cb46da20e3e786d8719dd39c6dc9f3c8"
	const next = "sha256:5006ecfe05c81fb826def0fb2625aa35fd07d7d3f057eab2850be9a69035bd1c"
	for _, captured := range []string{old, next, "sha256:" + digest(nil)} {
		if got := approvedImage("news-prepare", captured); got != next {
			t.Fatalf("news-prepare must use the verified inbox image, got %v", got)
		}
		if approvedImage("unrelated", captured) != captured {
			t.Fatal("unrelated service binding changed")
		}
	}
}

func TestBindCapture(t *testing.T) {
	const old = "news-vm113-123456abcdef"
	const cp = "news-vm113-987654abcdef"
	host := VMHost{Boot: "aaaaaaaa-1111-2222-3333-111111111111", Directory: [2]uint64{2, 3}, Lock: [2]uint64{2, 4}}
	var rows []document
	var live []LiveWriter
	for i := 0; i < 7; i++ {
		n := "svc" + strconv.Itoa(i)
		id := digest([]byte(n))
		w := LiveWriter{"project", n, digest([]byte(id)), "sha256:" + id, "test"}
		rows = append(rows, document{"service": n, "container_id": id, "network_mode": w.Network, "image_id": w.Image})
		live = append(live, w)
	}
	groups := []document{{"project": "project", "writers": rows}}
	plan := document{"projects": groups, "checkpoint_id": old, "archive_directory": "/srv/news-ru-checkpoint-archive/" + old, "components": []document{{"container_id": rows[0]["container_id"]}}}
	raw := canonical(document{"independent_writer_roster": groups, "independent_plan_sha256": digest(canonical(plan)), "plan": plan})
	keys, e := WriterKeys(raw)
	if e != nil || len(keys) != 7 {
		t.Fatal(e)
	}
	check := func() ([]byte, error) { return BindCapture(raw, live, host, cp, digest(nil), 166) }
	b, e := check()
	if e != nil {
		t.Fatal(e)
	}
	a := decode(b)
	p := object(a["plan"])
	if p["checkpoint_id"] != cp || object(list(p["components"])[0])["container_id"] != live[0].ID || a["independent_plan_sha256"] != digest(canonical(p)) || number(a["paused_activation_revision"]) != 166 {
		t.Fatal("plan mismatch")
	}
	for _, mode := range []string{"changed_image", "network", "wrong_project", "duplicate", "service", "id", "mount", "lock"} {
		save, h := live[0], host
		switch mode {
		case "changed_image":
			live[0].Image = live[1].Image
		case "network":
			live[0].Network = "other"
		case "wrong_project":
			live[0].Project = "other"
		case "duplicate":
			live[0] = live[1]
		case "service":
			live[0].Service = "other"
		case "id":
			live[0].ID = live[1].ID
		case "mount":
			host.Lock[0]++
		case "lock":
			host.Lock = host.Directory
		}
		if b, e := check(); b != nil || e == nil {
			t.Error(mode)
		}
		live[0], host = save, h
	}
}
