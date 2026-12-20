package main

import (
	"errors"
	"strconv"
	"strings"
)

func maintenanceFields(raw, expected string) map[string]string {
	fields := map[string]string{}
	for _, line := range strings.Split(strings.TrimSuffix(raw, "\n"), "\n") {
		name, value, ok := strings.Cut(line, "=")
		if !ok || name == "" || strings.ContainsAny(value, "=\r\x00") || strings.TrimSpace(value) != value {
			return nil
		}
		if _, exists := fields[name]; exists {
			return nil
		}
		fields[name] = value
	}
	names := strings.Split(expected, ",")
	if len(fields) != len(names) {
		return nil
	}
	for _, name := range names {
		if _, ok := fields[name]; !ok {
			return nil
		}
	}
	return fields
}

func maintenanceProbe(run func(string, ...string) (string, error), pid int) error {
	const ctl = "/usr/bin/systemctl"
	const props = "ActiveState,MainPID,ControlPID,Job,LoadState"
	const ownProps = "Type,ActiveState,MainPID"
	busy := errors.New("MAINTENANCE_BUSY")
	if pid <= 0 || run == nil {
		return busy
	}
	for _, service := range []string{"news113-pg-drill", "news113-sender-preflight", "news113-storage-compatibility"} {
		unit := service + ".service"
		raw, err := run(ctl, "show", unit, "-p", props)
		if err != nil {
			return busy
		}
		state := maintenanceFields(raw, props)
		if state == nil {
			return busy
		}
		var after, jobs string
		var own map[string]string
		if job := state["Job"]; job != "" {
			id, e := strconv.ParseUint(job, 10, 32)
			if e != nil || id == 0 || strconv.FormatUint(id, 10) != job {
				return busy
			}
			after, err = run(ctl, "show", unit, "-p", "After", "--value")
			if err != nil || strings.ContainsAny(strings.TrimSuffix(after, "\n"), "\r\n\x00") {
				return busy
			}
			raw, err = run(ctl, "show", "news113-full-checkpoint.service", "-p", ownProps)
			if err != nil {
				return busy
			}
			own = maintenanceFields(raw, ownProps)
			if own == nil {
				return busy
			}
			jobs, err = run(ctl, "list-jobs", "--no-pager", "--no-legend", "--plain", "--full")
			if err != nil {
				return busy
			}
		}
		if !maintenanceClear(service, state, own, after, jobs, pid) {
			return busy
		}
	}
	output, err := run("/usr/bin/docker", "ps", "-q", "--filter", "name=news-pg-drill-")
	if err != nil || strings.TrimSpace(output) != "" {
		return errors.New("RESTORE_ACTIVE")
	}
	return nil
}
