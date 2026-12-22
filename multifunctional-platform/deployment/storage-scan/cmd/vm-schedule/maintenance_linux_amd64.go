package main

import (
	"slices"
	"strconv"
	"strings"
)

// maintenanceClear mirrors waiting_behind_checkpoint. A queued start is
// harmless only when systemd explicitly orders it after this running oneshot.
func maintenanceClear(service string, state, own map[string]string, after, jobs string, pid int) bool {
	job, ok := state["Job"]
	if !ok || state["LoadState"] != "loaded" || (state["ActiveState"] != "failed" && state["ActiveState"] != "inactive") || state["MainPID"] != "0" || state["ControlPID"] != "0" {
		return false
	}
	if job == "" {
		return true
	}
	if !slices.Contains(strings.Fields(after), "news113-full-checkpoint.service") || own["Type"] != "oneshot" || own["ActiveState"] != "activating" || own["MainPID"] != strconv.Itoa(pid) {
		return false
	}
	unit := service + ".service"
	found := false
	for _, line := range strings.Split(jobs, "\n") {
		row := strings.Fields(line)
		if !slices.Contains(row, unit) {
			continue
		}
		if found || !slices.Equal(row, []string{job, unit, "start", "waiting"}) {
			return false
		}
		found = true
	}
	return found
}
