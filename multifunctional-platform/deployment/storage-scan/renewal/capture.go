package renewal

import (
	"bytes"
	"errors"
	"regexp"
	"sort"
	"strings"
	"time"
	"unicode/utf8"
)

var captureID = regexp.MustCompile("^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
var badCapture = errors.New("RENEWAL_CAPTURE_INVALID")

func captureIDs(values []any, limit int) []string {
	if len(values) == 0 || len(values) > limit {
		return nil
	}
	out := make([]string, len(values))
	for i, value := range values {
		id, _ := value.(string)
		if !captureID.MatchString(id) {
			return nil
		}
		out[i] = id
	}
	sort.Strings(out)
	for i := 1; i < len(out); i++ {
		if out[i] == out[i-1] {
			return nil
		}
	}
	return out
}

func checkWriters(rows []any, expected []string) bool {
	if len(rows) == 0 || len(rows) != len(expected) {
		return false
	}
	services := make([]string, len(rows))
	last := ""
	for i, v := range rows {
		row := object(v)
		project, _ := row["project"].(string)
		service, _ := row["service"].(string)
		identity := project + "\x00" + service
		if len(row) != 5 || !captureID.MatchString(project) || !captureID.MatchString(service) || identity <= last {
			return false
		}
		for _, k := range []string{"container_id", "image_id", "network_mode"} {
			s, _ := row[k].(string)
			if s == "" || utf8.RuneCountInString(s) > 256 || strings.IndexFunc(s, func(r rune) bool { return r < 32 }) >= 0 {
				return false
			}
		}
		last = identity
		services[i] = service
	}
	sort.Strings(services)
	for i, id := range services {
		if id != expected[i] {
			return false
		}
	}
	return true
}

type captureSummary struct {
	writers        []string
	components     []string
	times          []document
	opened, closed string
}

// Validate both quiescence observations for each component, in order.
// This evidence alone does not grant admission or prove external exclusion.
func inspectCapture(raw, roster []byte, cp string, mandate document) (captureSummary, error) {
	var zero captureSummary
	if len(raw) > 4<<20 || len(roster) > 256<<10 || !checkpointName.MatchString(cp) {
		return zero, badCapture
	}
	d := decode(raw)
	ids := captureIDs(list(mandate["components"]), 64)
	writers := captureIDs(list(object(mandate["rules"])["expected_writers"]), 256)
	if len(d) != 15 || d["schema"] != "storage-checkpoint-capture-evidence-v2" || d["state"] != "captured_unsigned" || d["capture_authorization"] != "caller_supplied_unverified" ||
		d["boundary_signature"] != "absent" || d["owner_generation_evidence"] != "absent" || d["instance_id"] != instance || d["profile"] != "news" || d["checkpoint_id"] != cp || d["fence_id"] != "fence-"+cp ||
		ids == nil || !bytes.Equal(canonical(ids), canonical(d["approved_component_ids"])) || d["approved_component_set_sha256"] != digest(canonical(ids)) ||
		!bytes.Equal(canonical(d["writer_roster"]), roster) || !checkWriters(list(d["writer_roster"]), writers) {
		return zero, badCapture
	}
	interval := object(d["capture_interval"])
	rows := list(d["captures"])
	checks := list(d["quiescence_checks"])
	if len(interval) != 2 || len(rows) != len(ids) || len(checks) != 2*len(ids) {
		return zero, badCapture
	}
	var prev time.Time
	var times []document
	for i, id := range ids {
		row := object(rows[i])
		facts := object(row["facts"])
		payload := object(facts["facts"])
		start, _ := row["started_at"].(string)
		end, _ := row["finished_at"].(string)
		a, b := stamp(start), stamp(end)
		if len(row) != 4 || row["component_id"] != id || len(facts) != 2 || payload["component_id"] != id || facts["facts_sha256"] != digest(canonical(payload)) ||
			!strings.HasSuffix(start, "Z") || !strings.HasSuffix(end, "Z") || a.IsZero() || b.Before(a) || a.Before(prev) ||
			i == 0 && interval["opened_at"] != start || i == len(ids)-1 && interval["closed_at"] != end {
			return zero, badCapture
		}
		for j, phase := range []string{"before", "after"} {
			check := object(checks[2*i+j])
			if len(check) != 3 || check["component_id"] != id || check["phase"] != phase || check["checked_at"] != []string{start, end}[j] {
				return zero, badCapture
			}
		}
		prev = b
		times = append(times, document{"component_id": id, "started_at": start, "finished_at": end})
	}
	return captureSummary{writers, ids, times, interval["opened_at"].(string), interval["closed_at"].(string)}, nil
}
