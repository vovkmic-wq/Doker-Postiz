package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"news113/storage-scan/renewal"
	"os"
	"strconv"
	"syscall"
)

const livePolicy = "45dff11a10e30f85ab1dcf9665557b18d527972b4d2c30d63e8f2538fa51d8c5"

func checkpointRoster(raw []byte) (int, error) {
	if !dryClear(string(raw)) {
		return 0, busy
	}
	var info struct {
		Hold struct {
			Active   int   `json:"active_sources"`
			Revision int64 `json:"polling_rev"`
		} `json:"hold"`
		Storage struct {
			Reason string `json:"reason_code"`
		} `json:"storage"`
		Performed *bool `json:"capture_performed"`
	}
	if json.Unmarshal(raw, &info) != nil || info.Performed == nil || *info.Performed || info.Hold.Revision <= 0 || info.Hold.Active < 1 || info.Storage.Reason != "VERIFIED_BACKUP_ONLY" {
		return 0, badRead
	}
	return info.Hold.Active, nil
}
func archiveIdentity() (string, error) {
	return checkpointRun("/usr/bin/findmnt", "-n", "-o", "UUID", "--mountpoint", archive, "-t", "ext4")
}

// Docker can outlive a disconnected importer and its shared lock. After
// acquiring the exclusive lock, reject even a created or restarting writer.
func inboxIdle(run checkpointExec) error {
	out, e := run("/usr/bin/docker", "--host=unix:///var/run/docker.sock", "ps", "-aq", "--no-trunc", "--filter", "name=^/news113-inbox-once$")
	if e != nil {
		return errors.New("CHECKPOINT_INBOX_STATE_UNKNOWN")
	}
	if out != "" {
		return busy
	}
	return nil
}

func cycleGo(d decision, job string, probe bool) (err error) {
	if !probe {
		if d.Action != "start" {
			return badRead
		}
		if e := renewal.WaitCapturePressure(context.Background()); e != nil {
			return e
		}
	}
	release, e := lockCycle(jobs)
	if e != nil {
		return e
	}
	defer func() {
		if closeErr := release(); err == nil {
			err = closeErr
		}
	}()
	if e = inboxIdle(checkpointRun); e != nil {
		return e
	}
	if !probe {
		// The pre-lock wait can outlive the earlier maintenance check.
		if e = maintenanceProbe(checkpointRun, os.Getpid()); e != nil {
			return e
		}
	}
	root, e := os.OpenRoot(rootPath)
	if e != nil {
		return badRead
	}
	defer root.Close()
	r, pinned, e := loadReceiver(root)
	if e != nil || r.Trust.ManifestHash != d.Hash || r.Trust.Sequence != d.Sequence || sum(r.Previous.Policy) != livePolicy {
		return badRead
	}
	identity := sum(r.Previous.Renewal)
	if job != jobs+"/job-"+identity || !switchAbsent(job) {
		return busy
	}
	uuid, e := archiveIdentity()
	if e != nil || uuid == "" {
		return badRead
	}
	stable := func() error {
		now, e := archiveIdentity()
		if e != nil || now != uuid {
			return badRead
		}
		fresh, e := os.OpenRoot(rootPath)
		if e != nil {
			return badRead
		}
		defer fresh.Close()
		_, files, e := loadReceiver(fresh)
		if e != nil || !sameSet(pinned, files) {
			return errors.New("NEWS_PREDECESSOR_CHANGED")
		}
		return checkpointScope(jobs, checkpointHash)
	}
	_, raw, e := checkedPackage("news-vm113-"+switchToken()[:12], 65, nil, true, probe)
	if e != nil {
		return e
	}
	count, e := checkpointRoster(raw)
	if e != nil {
		return e
	}
	if e = stable(); e != nil {
		return e
	}
	profile, e := readProfilePin(profileDir)
	if e != nil {
		return e
	}
	expectedRevision, e := probeControl(raw, count, profile)
	if e != nil {
		return e
	}
	if probe {
		if e = restoreCheck(); e != nil {
			return e
		}
		fmt.Println("CYCLE_PROBE_OK", d.Sequence, count)
		return nil
	}
	latest, path, e := checkpointPlan()
	if e != nil || latest.Action != "start" || latest.Hash != d.Hash || path != job {
		return badRead
	}
	var cp, folder string
	v := renewal.VMInput{Policy: r.Previous.Policy}
	cmd, e := controlTool(context.Background(), identity+":"+strconv.FormatInt(expectedRevision, 10), profile)
	if e != nil {
		return e
	}
	proof := writerProof{}
	startStates := dryWriterStates(raw)
	if e = renewal.CheckCapturePressure(context.Background()); e != nil {
		return e
	}
	e = withControlBarrier(cmd, count, func(rev int64, alive func() bool, stopped func() error) (failure error) {
		if rev != expectedRevision+1 {
			return badRead
		}
		if !alive() {
			return busy
		}
		defer func() {
			if failure == nil || !alive() {
				return
			}
			_, preview, readErr := livePackage("news-vm113-"+switchToken()[:12], 65, nil, true)
			if readErr != nil || !alive() {
				return
			}
			failure = proof.abort(failure, startStates, preview, rev)
		}()
		raw, e := prepareTool(rev, false)
		if e != nil {
			return e
		}
		cp, v.Pending, e = pendingPlan(raw, rev)
		if e != nil {
			return e
		}
		folder = jobs + "/" + cp
		dir, e := switchDir(folder, true)
		if e != nil {
			return e
		}
		defer dir.Close()
		v.Package, e = journalRead(dir, "package.json", true)
		if e != nil {
			return e
		}
		_, e = renewal.CaptureRequest(v.Pending, v.Package, rev, livePolicy)
		if e != nil {
			return e
		}
		if e = stable(); e != nil {
			return e
		}
		arm := func() error { return armCapture(jobs, identity, dir, cp, v.Pending, alive) }
		output, e := captureNative(v, rev, cp, uuid, alive, stopped, stable, arm, &proof)
		if e != nil {
			return e
		}
		v.Result, e = renewal.CaptureResult(output)
		if e != nil {
			return e
		}
		if e = restoreFile(dir, "capture-result.json", v.Result); e != nil {
			return e
		}
		v.Capture, e = readSwitchPath(archive + "/" + cp + "/capture.json")
		if e != nil {
			return e
		}
		_, e = v.RestoreRequest(uuid)
		return e
	})
	if e != nil {
		// Read back the live roster after the control process has exited.
		// Never infer a resume or force a manual pause open from a pipe error.
		preview, readErr := prepareTool(65, true)
		n, parseErr := checkpointRoster(preview)
		if readErr != nil || parseErr != nil || n != count {
			return errors.Join(e, errors.New("CHECKPOINT_RECOVERY_UNCONFIRMED"))
		}
		var abort *safeCaptureAbort
		if errors.As(e, &abort) && abort.partialResumed {
			// No capture step ran before RELEASED. Preserve the intent for
			// audit, but allow a fresh attempt under the same predecessor.
			if err := stable(); err != nil {
				return errors.Join(e, err)
			}
			return errors.Join(e, retirePartial(jobs, identity, cp, v.Pending))
		}
		return e
	}
	fmt.Println("WRITERS_RESTORED", cp, strconv.Itoa(count))
	recheck := func() error {
		if e := stable(); e != nil {
			return e
		}
		data, e := switchInputs([]string{folder + "/package.json", folder + "/capture-result.json", archive + "/" + cp + "/capture.json"})
		if e != nil || !bytes.Equal(data[0], v.Package) || !bytes.Equal(data[1], v.Result) || !bytes.Equal(data[2], v.Capture) {
			return badRead
		}
		return nil
	}
	return restoreOnce(job, folder, cp, v.Pending, v.Policy, r.Previous.Backup, recheck, func() ([]byte, error) {
		return v.RestoreIsolated(context.Background(), uuid, "/var/tmp", recheck)
	})
}
func pendingPlan(raw []byte, rev int64) (string, []byte, error) {
	obj := switchObject(raw)
	cp, _ := obj["checkpoint"].(string)
	pkg, _ := obj["package_sha256"].(string)
	plan, _ := obj["plan_sha256"].(string)
	if len(obj) != 5 || !cpName.MatchString(cp) || !observerDigest.MatchString(pkg) || !observerDigest.MatchString(plan) || obj["capture_performed"] != false || obj["activation_revision"] != json.Number(strconv.FormatInt(rev, 10)) || rev <= 0 {
		return "", nil, badRead
	}
	b, e := json.Marshal(obj)
	return cp, b, e
}

// Keep preflight failures outside the job namespace. Only the atomic rename
// commits the intent to capture; a committed attempt always needs readback.
func armCapture(base, identity string, dir *os.File, cp string, pending []byte, alive func() bool) error {
	if !observerDigest.MatchString(identity) || !cpName.MatchString(cp) || switchObject(pending)["checkpoint"] != cp || !alive() {
		return badRead
	}
	parent, e := switchDir(base, true)
	if e != nil {
		return e
	}
	defer parent.Close()
	tmp := ".arm-" + switchToken()
	if e = syscall.Mkdirat(int(parent.Fd()), tmp, 0700); e != nil {
		return e
	}
	j, e := switchDir(base+"/"+tmp, true)
	if e != nil {
		return e
	}
	defer j.Close()
	if e = restoreFile(j, "pending.json", pending); e != nil {
		return e
	}
	if !alive() {
		return busy
	}
	marker, _ := json.Marshal(map[string]string{"checkpoint": cp, "state": "started"})
	if e = restoreFile(dir, "capture-started.json", marker); e != nil {
		return e
	}
	if !alive() {
		return busy
	}
	return switchRename(parent, tmp, "job-"+identity)
}

func retirePartial(base, identity, cp string, pending []byte) error {
	if !observerDigest.MatchString(identity) || !cpName.MatchString(cp) || switchObject(pending)["checkpoint"] != cp {
		return badRead
	}
	parent, e := switchDir(base, true)
	if e != nil {
		return e
	}
	defer parent.Close()
	name := "job-" + identity
	j, e := switchDir(base+"/"+name, true)
	if e != nil {
		return e
	}
	defer j.Close()
	names, e := j.Readdirnames(-1)
	if e != nil || len(names) != 1 || names[0] != "pending.json" {
		return badRead
	}
	got, e := journalRead(j, "pending.json", true)
	if e != nil || !bytes.Equal(got, pending) {
		return badRead
	}
	d, e := switchDir(base+"/"+cp, true)
	if e != nil {
		return e
	}
	defer d.Close()
	marker, _ := json.Marshal(map[string]string{"checkpoint": cp, "state": "started"})
	got, e = journalRead(d, "capture-started.json", true)
	if e != nil || !bytes.Equal(got, marker) || !switchAbsent(base+"/"+cp+"/capture-result.json") {
		return badRead
	}
	return switchRename(parent, name, "aborted-"+identity+"-"+cp)
}
