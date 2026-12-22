package renewal

import "testing"

func sampleCapture(cp string) (document, document) {
	ids := []any{"db", "files"}
	roster := []any{document{"project": "news", "service": "rss", "image_id": "image", "container_id": "container", "network_mode": "internal"}}
	mandate := document{"components": ids, "rules": document{"expected_writers": []any{"rss"}}}
	a, b, c := "2026-12-20T01:00:00Z", "2026-12-20T01:00:01Z", "2026-12-20T01:00:02Z"
	var rows, checks []any
	for i, id := range ids {
		payload := document{"component_id": id}
		start, end := []string{a, b}[i], []string{b, c}[i]
		rows = append(rows, document{"component_id": id, "started_at": start, "finished_at": end, "facts": document{"facts": payload, "facts_sha256": digest(canonical(payload))}})
		checks = append(checks, document{"component_id": id, "phase": "before", "checked_at": start}, document{"component_id": id, "phase": "after", "checked_at": end})
	}
	return document{"schema": "storage-checkpoint-capture-evidence-v2", "state": "captured_unsigned", "capture_authorization": "caller_supplied_unverified", "boundary_signature": "absent", "owner_generation_evidence": "absent", "instance_id": instance, "profile": "news", "checkpoint_id": cp, "fence_id": "fence-" + cp, "approved_component_ids": ids, "approved_component_set_sha256": digest(canonical(ids)), "writer_roster": roster, "capture_interval": document{"opened_at": a, "closed_at": c}, "captures": rows, "quiescence_checks": checks}, mandate
}
func TestCaptureRejectsDrift(t *testing.T) {
	cp := "news-vm113-123456abcdef"
	for _, mode := range []string{"valid", "overlap", "missing", "wrong_phase", "changed_writer", "facts", "close", "duplicate", "different_roster"} {
		t.Run(mode, func(t *testing.T) {
			d, m := sampleCapture(cp)
			rows, checks := list(d["captures"]), list(d["quiescence_checks"])
			switch mode {
			case "overlap":
				start := object(rows[0])["started_at"]
				object(rows[1])["started_at"] = start
				object(checks[2])["checked_at"] = start
			case "missing":
				d["quiescence_checks"] = checks[:3]
			case "wrong_phase":
				object(checks[1])["phase"] = "before"
			case "changed_writer":
				object(list(d["writer_roster"])[0])["service"] = "other"
			case "facts":
				object(object(object(rows[0])["facts"])["facts"])["bytes"] = 1
			case "close":
				object(d["capture_interval"])["closed_at"] = object(rows[0])["finished_at"]
			case "duplicate":
				m["components"] = []any{"db", "db"}
			}
			roster := canonical(d["writer_roster"])
			if mode == "different_roster" {
				roster = []byte("[]")
			}
			_, err := inspectCapture(canonical(d), roster, cp, m)
			if (err == nil) != (mode == "valid") {
				t.Fatal(mode, err)
			}
		})
	}
}
