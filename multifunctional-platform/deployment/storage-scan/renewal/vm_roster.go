package renewal

import (
	"maps"
	"sort"
)

func vmRoster(groups []any, readback document) ([]byte, error) {
	const count = 7
	if len(readback) != count {
		return nil, badCapture
	}
	rows := make([]document, 0, count)
	seen := make(map[string]bool, count)
	for _, raw := range groups {
		group := object(raw)
		project, _ := group["project"].(string)
		writers, ok := group["writers"].([]any)
		if project == "" || !ok || writers == nil || len(writers) > count-len(rows) {
			return nil, badCapture
		}
		for _, item := range writers {
			writer := object(item)
			service, _ := writer["service"].(string)
			id, _ := writer["container_id"].(string)
			running, _ := object(readback[id])["running"].(bool)
			if service == "" || id == "" || seen[id] || !running {
				return nil, badCapture
			}
			seen[id] = true
			row := maps.Clone(writer)
			row["project"] = project
			rows = append(rows, row)
		}
	}
	// Seven distinct keys found in the seven-entry readback prove exact coverage.
	if len(rows) != count {
		return nil, badCapture
	}
	sort.SliceStable(rows, func(i, j int) bool {
		a, b := rows[i], rows[j]
		if a["project"] != b["project"] {
			return a["project"].(string) < b["project"].(string)
		}
		return a["service"].(string) < b["service"].(string)
	})
	data := canonical(rows)
	if data == nil {
		return nil, badCapture
	}
	return data, nil
}
