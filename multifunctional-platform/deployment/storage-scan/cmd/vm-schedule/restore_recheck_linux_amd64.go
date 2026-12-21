package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"news113/storage-scan/renewal"
	"os"
	"strings"
	"syscall"
	"time"
)

// A separate, operator-attested recovery path. Never called by the timer.
// The original job and both attempt markers must remain intact throughout.
type restoreRetry struct {
	probe  bool
	record []byte
}

func restoreMatch(d *os.File, name string, want []byte) bool {
	got, err := journalRead(d, name, true)
	return err == nil && bytes.Equal(got, want)
}

func (r restoreRetry) validate(j, d *os.File, marker []byte) error {
	if !restoreMatch(j, "restore-attempt.json", marker) || !restoreMatch(d, "restore-started.json", marker) {
		return restoreUnknown
	}
	for _, item := range []struct {
		dir  *os.File
		name string
	}{{j, "restore-recheck-attempt.json"}, {d, "restore-recheck-started.json"}, {j, "restore-recheck-outcome.json"}, {j, "restore-result.json"}} {
		if _, err := journalRead(item.dir, item.name, true); !errors.Is(err, syscall.ENOENT) {
			return restoreUnknown
		}
	}
	names, err := j.Readdirnames(-1)
	if err != nil {
		return restoreUnknown
	}
	for _, n := range names {
		if strings.HasPrefix(n, ".verified-") {
			return restoreUnknown
		}
	}
	return nil
}

func (r restoreRetry) readback(j, d *os.File, marker []byte) error {
	if !restoreMatch(j, "restore-attempt.json", marker) || !restoreMatch(d, "restore-started.json", marker) ||
		!restoreMatch(j, "restore-recheck-attempt.json", r.record) || !restoreMatch(d, "restore-recheck-started.json", r.record) {
		return restoreUnknown
	}
	return nil
}

func (r restoreRetry) outcome(j *os.File, state string, cause error) error {
	code := ""
	if cause != nil {
		code = "RESTORE_RECHECK_FAILED"
		if errors.Is(cause, renewal.ErrRestorePressure) {
			code = renewal.ErrRestorePressure.Error()
		}
	}
	raw, _ := json.Marshal(map[string]string{"attempt_sha256": sum(r.record), "state": state, "error_code": code, "at": time.Now().UTC().Format(time.RFC3339Nano)})
	if err := restoreFile(j, "restore-recheck-outcome.json", raw); err != nil {
		return err
	}
	return nil
}

func priorRestoreStopped(run checkpointExec) error {
	const props = "LoadState,ActiveState,MainPID,ControlPID,Job"
	out, err := run("/usr/bin/systemctl", "show", "news113-full-checkpoint.service", "-p", props)
	f := maintenanceFields(out, props)
	if err != nil || f["LoadState"] != "loaded" || f["ActiveState"] != "inactive" && f["ActiveState"] != "failed" || f["MainPID"] != "0" || f["ControlPID"] != "0" || f["Job"] != "" {
		return busy
	}
	for _, filter := range []string{"name=^/news-checkpoint-restore-", "label=local.codex.news-checkpoint"} {
		out, err = run("/usr/bin/docker", "--host=unix:///var/run/docker.sock", "ps", "-aq", "--no-trunc", "--filter", filter)
		if err != nil || out != "" {
			return restoreUnknown
		}
	}
	return nil
}

func restoreRecheck(args []string) (err error) {
	if len(args) != 4 || !cpName.MatchString(args[0]) || !observerDigest.MatchString(args[1]) || !observerDigest.MatchString(args[2]) || args[3] != "stopped" && args[3] != "check" || os.Geteuid() != 0 {
		return badRead
	}
	cp, id, hash := args[0], args[1], args[2]
	release, e := lockCycle(jobs)
	if e != nil {
		return e
	}
	defer func() { err = errors.Join(err, release()) }()
	if e = maintenanceProbe(checkpointRun, os.Getpid()); e != nil {
		return e
	}
	if e = priorRestoreStopped(checkpointRun); e != nil {
		return e
	}
	if e = checkpointScope(jobs, checkpointHash); e != nil {
		return e
	}
	root, e := os.OpenRoot(rootPath)
	if e != nil {
		return badRead
	}
	r, old, e := loadReceiver(root)
	root.Close()
	if e != nil || sum(r.Previous.Renewal) != id || sum(r.Previous.Policy) != livePolicy {
		return badRead
	}
	uuid, e := archiveIdentity()
	if e != nil || uuid == "" {
		return badRead
	}
	job, dir := jobs+"/job-"+id, jobs+"/"+cp
	paths := []string{job + "/pending.json", dir + "/package.json", dir + "/capture-result.json", archive + "/" + cp + "/capture.json", dir + "/capture-started.json"}
	files, e := switchInputs(paths)
	marker, _ := json.Marshal(map[string]string{"checkpoint": cp, "state": "started"})
	if e != nil || sum(files[3]) != hash || !bytes.Equal(files[4], marker) || switchObject(files[0])["checkpoint"] != cp {
		return badRead
	}
	v := renewal.VMInput{Policy: r.Previous.Policy, Pending: files[0], Package: files[1], Result: files[2], Capture: files[3]}
	request, e := v.RestoreRequest(uuid)
	if e != nil {
		return e
	}
	check := func() error {
		current, e := os.OpenRoot(rootPath)
		if e != nil {
			return badRead
		}
		defer current.Close()
		now, f, e := loadReceiver(current)
		if e != nil || now.Trust.Sequence != r.Trust.Sequence || !sameSet(old, f) {
			return badRead
		}
		volume, e := archiveIdentity()
		if e != nil || volume != uuid {
			return badRead
		}
		actual, e := switchInputs(paths)
		if e != nil {
			return e
		}
		for i, b := range actual {
			if !bytes.Equal(b, files[i]) {
				return badRead
			}
		}
		return nil
	}
	record, _ := json.Marshal(map[string]string{"checkpoint": cp, "previous": id, "capture_sha256": hash, "request_sha256": sum(request), "pending_sha256": sum(v.Pending), "prior_confirmed": args[3], "at": time.Now().UTC().Format(time.RFC3339Nano)})
	retry := &restoreRetry{probe: args[3] == "check", record: record}
	guard := func() error {
		if e := priorRestoreStopped(checkpointRun); e != nil {
			return e
		}
		return check()
	}
	if e = restoreAttempt(job, dir, cp, v.Pending, v.Policy, r.Previous.Backup, guard, func() ([]byte, error) {
		return v.RestoreIsolated(context.Background(), uuid, "/var/tmp", check)
	}, retry); e != nil {
		return e
	}
	if retry.probe {
		fmt.Println("RESTORE_RECHECK_READY", cp)
		return nil
	}
	fmt.Println("RESTORE_RECHECK_VERIFIED", cp)
	return nil
}
