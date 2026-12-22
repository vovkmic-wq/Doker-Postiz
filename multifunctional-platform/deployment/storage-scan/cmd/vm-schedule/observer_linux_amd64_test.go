package main

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
)

func TestObserverPolicy(t *testing.T) {
	ids := []string{}
	rows := []observerRow{}
	for i := range 14 {
		id := fmt.Sprintf("a-%d", i)
		ids = append(ids, id)
		rows = append(rows, observerRow{id + ".tar", sum([]byte(id)), id, 10})
	}
	limits := map[string]any{"mount_path": archive, "volume_id": "checkpoint-archive", "soft_free_bytes": 100, "soft_free_inodes": 50}
	policy := map[string]any{"mandate": map[string]any{"components": ids, "rules": map[string]any{"volumes": []any{limits}}}}
	check := func(valid bool) {
		b, _ := json.Marshal(map[string]any{"instance_id": "news-ru-production-vm113", "checkpoint_id": "news-vm113-111111111111", "components": rows})
		p, _ := json.Marshal(policy)
		plan, e := parseObserver(p, b)
		if (e == nil) != valid || valid && (plan.softBytes != 100 || plan.softInodes != 50) {
			t.Fatal(e)
		}
	}
	check(true)
	saved := rows[0]
	for _, name := range []string{"..", ".", "a/b", rows[1].Artifact, strings.Repeat("x", 101)} {
		rows[0].Artifact = name
		check(false)
	}
	rows[0] = saved
	rows[0].Size = 1 << 60
	check(false)
	rows[0] = saved
	rows[0].ID = rows[1].ID
	check(false)
	rows[0] = saved
	rows[0].Hash = "bad"
	check(false)
	rows[0] = saved
	limits["soft_free_bytes"] = 0
	check(false)
}
