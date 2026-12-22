package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"news113/storage-scan/renewal"
	"os"
	"syscall"
	"time"
)

// verifyRecord is encoded with sorted keys to match the VMInput contract.
func verifyRecord(v renewal.VMInput, cp string) ([]byte, error) {
	if !cpName.MatchString(cp) || !observerDigest.MatchString(v.Previous) || v.Sequence < 12 || len(v.Backup) > 65536 || len(v.Restore) > 65536 {
		return nil, badRead
	}
	if e := renewal.VerifyVMRecovery(v.Backup, v.Restore, v.Policy); e != nil {
		return nil, e
	}
	if switchObject(v.Backup)["checkpoint_id"] != cp {
		return nil, badRead
	}
	return json.Marshal(map[string]any{"state": "verified", "checkpoint": cp, "components": 14, "backup": sum(v.Backup), "restore": sum(v.Restore), "capture": sum(v.Capture), "previous": v.Previous, "sequence": v.Sequence})
}

func newerBackup(old, next []byte) bool {
	read := func(b []byte) time.Time {
		s, _ := switchObject(b)["verified_at"].(string)
		t, _ := time.Parse(time.RFC3339Nano, s)
		return t
	}
	a, b := read(old), read(next)
	return !a.IsZero() && b.After(a) && switchObject(old)["checkpoint_id"] != switchObject(next)["checkpoint_id"]
}

func verifyInputs(r renewal.Receiver, job string, current bool) (renewal.VMInput, observerPlan, error) {
	var plan observerPlan
	v := renewal.VMInput{Previous: sum(r.Previous.Renewal), Sequence: r.Trust.Sequence, Policy: r.Previous.Policy}
	var cp string
	if current {
		v.Backup, v.Restore = r.Previous.Backup, r.Previous.Restore
		cp, _ = switchObject(v.Backup)["checkpoint_id"].(string)
	} else {
		evidence, e := switchInputs([]string{job + "/verified.json", job + "/pending.json"})
		if e != nil || !bytes.Equal(evidence[0], evidence[1]) {
			return v, plan, badRead
		}
		v.Verified, v.Pending = evidence[0], evidence[1]
		cp, _ = switchObject(v.Verified)["checkpoint"].(string)
	}
	if !cpName.MatchString(cp) {
		return v, plan, badRead
	}
	if !current {
		folder := jobs + "/" + cp
		files, e := switchInputs([]string{folder + "/package.json", folder + "/capture-result.json", folder + "/backup.json", folder + "/restore.json"})
		if e != nil || !newerBackup(r.Previous.Backup, files[2]) {
			return v, plan, badRead
		}
		v.Package, v.Result, v.Backup, v.Restore = files[0], files[1], files[2], files[3]
		if err := v.CheckRecordedCapture(); err != nil {
			return v, plan, err
		}
	}
	var e error
	v.Capture, e = readSwitchPath(archive + "/" + cp + "/capture.json")
	if e != nil {
		return v, plan, e
	}
	v.Report, e = verifyRecord(v, cp)
	if e != nil {
		return v, plan, e
	}
	if current {
		// The current report names the active sequence. Bind its original capture
		// to the authenticated predecessor's immutable restoration job as well.
		ctx, e := readSwitchPath(rootPath + "/pins-trust/context.json")
		if e != nil {
			return v, plan, e
		}
		prior, _ := switchObject(ctx)["previous_renewal_sha256"].(string)
		if !observerDigest.MatchString(prior) {
			return v, plan, badRead
		}
		payload, id, e := vmPayload(prior, v.Sequence-1, v.Policy)
		if e != nil || id != cp || !bytes.Equal(payload["backup.json"], v.Backup) || !bytes.Equal(payload["restore.json"], v.Restore) || !bytes.Equal(payload["capture.json"], v.Capture) {
			return v, plan, badRead
		}
	} else if _, e = v.Documents(); e != nil {
		return v, plan, e
	}
	plan, e = parseObserver(v.Policy, v.Backup)
	return v, plan, e
}

func verifyWrite(job string, expected []byte, recheck func() error) error {
	const name = "archive-verified.json"
	d, e := switchDir(job, true)
	if e != nil {
		return e
	}
	defer d.Close()
	check := func() error {
		if err := recheck(); err != nil {
			return err
		}
		current, err := switchDir(job, true)
		if err != nil {
			return err
		}
		defer current.Close()
		a, e1 := d.Stat()
		b, e2 := current.Stat()
		if e1 != nil || e2 != nil || !os.SameFile(a, b) || observerMountID(d) != observerMountID(current) {
			return badRead
		}
		return nil
	}
	existing, e := journalRead(d, name, true)
	if e == nil {
		if !bytes.Equal(existing, expected) {
			return badRead
		}
		if e = check(); e != nil {
			return e
		}
	} else {
		if !errors.Is(e, syscall.ENOENT) {
			return e
		}
		tmp := ".verified-" + switchToken()
		if e = switchWrite(d, tmp, expected, true); e != nil {
			return e
		}
		if e = check(); e != nil {
			return e
		}
		b, e := journalRead(d, tmp, true)
		if e != nil || !bytes.Equal(b, expected) {
			return badRead
		}
		if e = switchRename(d, tmp, name); e != nil {
			return e
		}
	}
	saved, e := journalRead(d, name, true)
	if e != nil || !bytes.Equal(saved, expected) {
		return badRead
	}
	return d.Sync()
}

func verifyCLI(current bool) error {
	root, e := os.OpenRoot(rootPath)
	if e != nil {
		return badRead
	}
	defer root.Close()
	r, old, e := loadReceiver(root)
	if e != nil {
		return e
	}
	job := jobs + "/job-" + sum(r.Previous.Renewal)
	if !current {
		if _, e = os.Lstat(job); errors.Is(e, os.ErrNotExist) {
			return json.NewEncoder(os.Stdout).Encode(map[string]any{"state": "waiting", "sequence": r.Trust.Sequence})
		} else if e != nil {
			return e
		}
	}
	v, plan, e := verifyInputs(r, job, current)
	if e != nil {
		return e
	}
	d, e := switchDir(archive, false)
	if e != nil {
		return e
	}
	defer d.Close()
	if current {
		if e = observerFiles(d, plan.CP, plan.Rows, true, nil, nil); e != nil {
			return e
		}
	} else {
		mid := observerMountID(d)
		src, e := observerOpen(d, plan.CP, mid, syscall.O_DIRECTORY)
		if e != nil {
			return e
		}
		defer src.Close()
		for _, row := range plan.Rows {
			if e = observerStream(src, mid, row, false, io.Discard); e != nil {
				return e
			}
		}
	}
	recheck := func() error {
		fresh, err := os.OpenRoot(rootPath)
		if err != nil {
			return badRead
		}
		defer fresh.Close()
		other, files, err := loadReceiver(fresh)
		if err != nil || !sameSet(old, files) {
			return badRead
		}
		a, e1 := d.Stat()
		b, e2 := os.Stat(archive)
		if e1 != nil || e2 != nil || !os.SameFile(a, b) {
			return badRead
		}
		again, _, err := verifyInputs(other, job, current)
		if err != nil || !bytes.Equal(again.Report, v.Report) {
			return badRead
		}
		return nil
	}
	if current {
		e = recheck()
	} else {
		e = verifyWrite(job, v.Report, recheck)
	}
	if e != nil {
		return e
	}
	_, e = os.Stdout.Write(append(v.Report, '\n'))
	return e
}
