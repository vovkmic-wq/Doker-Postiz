package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"syscall"
	"time"
)

const checkpointHash = "0e3ed5e90a598fcf7f24cfe2eb54d500bd9f70b77b1323e2fdfb797085692c76"
const inspectScript = jobs + "/inspect.py"

var busy = errors.New("MAINTENANCE_BUSY")

func checkpointRun(path string, args ...string) (string, error) {
	timeout := 8 * time.Second
	if path == "/usr/bin/python3" {
		timeout = 90 * time.Second
	}
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	raw, e := exec.CommandContext(ctx, path, args...).Output()
	if e != nil {
		return "", errors.New("CHECKPOINT_PROBE_FAILED " + path)
	}
	return strings.TrimSpace(string(raw)), nil
}

type checkpointExec func(string, ...string) (string, error)

func checkpointSQL(run checkpointExec, q string) (string, error) {
	return run("/usr/bin/docker", "exec", "news-ru-production-vm113-postgres-1", "psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-U", "editorial", "-d", "news_ru_production_vm113_editorial", "-c", "begin read only;"+q+";commit;")
}
func drain(run checkpointExec, sleep func(time.Duration), probe bool) error {
	for i := 0; i <= 210; i++ {
		out, e := checkpointSQL(run, "select count(*) from editorial_news.prepare_claims where state in ('claimed','bound','model_started')")
		if e != nil {
			return e
		}
		if out == "0" {
			return nil
		}
		n, e := strconv.ParseUint(out, 10, 64)
		if probe || e != nil || n == 0 || i == 210 {
			return busy
		}
		if i == 0 {
			fmt.Println("DRAIN_WAIT")
		}
		sleep(4 * time.Second)
	}
	return busy
}
func dryClear(out string) bool {
	d := switchObject([]byte(out))
	var sections map[string]json.RawMessage
	if d["mode"] != "dry" || d["components"] != json.Number("14") || d["writers"] != json.Number("7") || json.Unmarshal([]byte(out), &sections) != nil {
		return false
	}
	st, h := switchObject(sections["storage"]), switchObject(sections["hold"])
	if st["maintenance_only"] != true || st["policy_revision"] != json.Number("14") || h["polling_state"] != "polling" || h["paused_targets"] != json.Number("2") {
		return false
	}
	for _, k := range []string{"active_claims", "ready_candidates", "open_dispatch", "mutation_leases"} {
		if h[k] != json.Number("0") {
			return false
		}
	}
	return true
}
func checkpointPending(dir string) (bool, error) {
	st, e := os.Lstat(dir)
	if errors.Is(e, os.ErrNotExist) {
		return false, nil
	}
	err := errors.New("CHECKPOINT_RECONCILIATION_REQUIRED")
	if e != nil || !st.IsDir() || st.Mode().Perm() != 0700 || st.Sys().(*syscall.Stat_t).Uid != 0 {
		return false, err
	}
	data, e := readSwitchPath(dir + "/verified.json")
	if e != nil || switchObject(data) == nil {
		return false, err
	}
	return true, nil
}
func checkpointPlan() (decision, string, error) {
	if e := checkpointScope(jobs, checkpointHash); e != nil {
		return decision{}, "", e
	}
	root, e := os.OpenRoot(rootPath)
	if e != nil {
		return decision{}, "", badRead
	}
	defer root.Close()
	v, _, e := loadReceiver(root)
	if e != nil {
		return decision{}, "", e
	}
	d, e := schedule(func(n string) ([]byte, error) { return readStrict(root, n) }, time.Now().UTC(), false)
	if e != nil || d.Hash != v.Trust.ManifestHash || d.Sequence != v.Trust.Sequence {
		return decision{}, "", errors.New("NEWS_SCHEDULE_CHANGED")
	}
	return d, jobs + "/job-" + sum(v.Previous.Renewal), nil
}
func checkpoint(probe bool) error {
	d, job, e := checkpointPlan()
	if e != nil {
		return e
	}
	pending, e := checkpointPending(job)
	if e != nil {
		return e
	}
	if pending {
		fmt.Println("AWAITING_SIGNER")
		return nil
	}
	fmt.Println("NEWS_BACKUP_BUDGET", d.Start.Format(time.RFC3339Nano), d.Deadline.Format(time.RFC3339Nano), d.Budget, d.Rate)
	if d.Warn {
		fmt.Println("NEWS_BACKUP_DEADLINE_RISK", int64(d.Slack))
	}
	if d.Action == "wait" && !probe {
		fmt.Println("WAITING", d.Start.Format(time.RFC3339Nano))
		return nil
	}
	if d.Action != "start" && d.Action != "wait" {
		return badRead
	}
	if e = drain(checkpointRun, time.Sleep, probe); e != nil {
		return e
	}
	if e = maintenanceProbe(checkpointRun, os.Getpid()); e != nil {
		return e
	}
	out, e := checkpointRun("/usr/bin/python3", "-I", "-B", inspectScript, "inspect")
	if e != nil {
		return e
	}
	if probe && d.Action == "wait" {
		if !strings.HasPrefix(out, "WAITING ") {
			return badRead
		}
		due, e := time.Parse(time.RFC3339Nano, strings.TrimPrefix(out, "WAITING "))
		if e != nil || !due.Equal(d.Start) {
			return badRead
		}
	} else if !dryClear(out) {
		return busy
	}
	paused, e := checkpointSQL(checkpointRun, "select paused from editorial_control where id='main'")
	if e != nil || paused != "t" {
		return busy
	}
	next, path, e := checkpointPlan()
	if e != nil || path != job || next.Hash != d.Hash || next.Action != d.Action {
		return errors.New("NEWS_PREDECESSOR_CHANGED")
	}
	if pending, e = checkpointPending(job); e != nil || pending {
		return busy
	}
	if probe {
		fmt.Println("CHECKPOINT_PROBE_OK", d.Sequence, d.Action)
		return nil
	}
	if e = os.Setenv("NEWS_PREDECESSOR_SHA", d.Hash); e != nil {
		return e
	}
	return syscall.Exec("/usr/bin/python3", []string{"python3", "-I", "-B", inspectScript, "run"}, os.Environ())
}
