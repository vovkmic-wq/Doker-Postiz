package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"news113/storage-scan/renewal"
	"os"
	"syscall"
)

var restoreUnknown = errors.New("RESTORE_RECONCILIATION_REQUIRED")

func restoreFile(d *os.File, name string, data []byte) error {
	if e := switchWrite(d, name, data, true); e != nil {
		return e
	}
	if e := d.Sync(); e != nil {
		return e
	}
	got, e := journalRead(d, name, true)
	if e != nil || !bytes.Equal(got, data) {
		return badRead
	}
	return nil
}

// A marker is durable before invoking any restore tool. After a crash even a
// complete pair is held for reconciliation until verified.json was committed.
func restoreOnce(job, folder, cp string, pending, policy, prior []byte, recheck func() error, run func() ([]byte, error)) error {
	return restoreAttempt(job, folder, cp, pending, policy, prior, recheck, run, nil)
}

func restoreAttempt(job, folder, cp string, pending, policy, prior []byte, recheck func() error, run func() ([]byte, error), retry *restoreRetry) error {
	if !cpName.MatchString(cp) || switchObject(pending)["checkpoint"] != cp || recheck == nil || run == nil {
		return badRead
	}
	j, e := switchDir(job, true)
	if e != nil {
		return e
	}
	defer j.Close()
	d, e := switchDir(folder, true)
	if e != nil {
		return e
	}
	defer d.Close()
	check := func() error {
		if e := recheck(); e != nil {
			return e
		}
		for _, f := range []*os.File{j, d} {
			before, e := f.Stat()
			if e != nil {
				return e
			}
			cur, e := switchDir(f.Name(), true)
			if e != nil {
				return e
			}
			now, e := cur.Stat()
			same := e == nil && os.SameFile(before, now) && observerMountID(cur) == observerMountID(f)
			cur.Close()
			if !same {
				return badRead
			}
		}
		data, e := journalRead(j, "pending.json", true)
		if e != nil || !bytes.Equal(data, pending) {
			return badRead
		}
		return nil
	}
	if e = check(); e != nil {
		return e
	}
	for _, name := range []string{"restore-started-after-preflight.json", "backup.json", "restore.json", "restore-result.json", "restore-preflight-failure-readback.json", "verified.json", "archive-verified.json"} {
		dir := d
		if name == "verified.json" || name == "archive-verified.json" {
			dir = j
		}
		if _, err := journalRead(dir, name, true); !errors.Is(err, syscall.ENOENT) {
			return restoreUnknown
		}
	}
	marker, _ := json.Marshal(map[string]string{"checkpoint": cp, "state": "started"})
	if retry != nil {
		if e = retry.validate(j, d, marker); e != nil {
			return e
		}
		if retry.probe {
			return check()
		}
		if e = restoreFile(j, "restore-recheck-attempt.json", retry.record); e != nil {
			return restoreUnknown
		}
		if e = restoreFile(d, "restore-recheck-started.json", retry.record); e != nil {
			return restoreUnknown
		}
		previous := check
		check = func() error {
			if e := previous(); e != nil {
				return e
			}
			return retry.readback(j, d, marker)
		}
	} else {
		if _, err := journalRead(d, "restore-started.json", true); !errors.Is(err, syscall.ENOENT) {
			return restoreUnknown
		}
		// Either directory may be replaced during recovery. The independent job
		// marker must survive a replacement of the checkpoint directory.
		if e = restoreFile(j, "restore-attempt.json", marker); e != nil {
			return restoreUnknown
		}
		if e = restoreFile(d, "restore-started.json", marker); e != nil {
			return restoreUnknown
		}
	}
	if e = check(); e != nil {
		return e
	}
	raw, e := run()
	if e != nil {
		if retry != nil {
			// A missing outcome leaves both attempt markers in place.
			// Never expose raw Docker/DB output through the CLI.
			_ = retry.outcome(j, "failed", e)
		}
		if errors.Is(e, renewal.ErrRestorePressure) {
			return errors.Join(restoreUnknown, renewal.ErrRestorePressure)
		}
		return restoreUnknown
	}
	if retry != nil {
		if e = retry.outcome(j, "returned", nil); e != nil {
			return restoreUnknown
		}
	}
	backup, receipt, e := renewal.ParseRestoreOutput(raw, policy, cp)
	if e != nil {
		return e
	}
	if !newerBackup(prior, backup) {
		return badRead
	}
	if e = check(); e != nil {
		return e
	}
	if e = restoreFile(d, "backup.json", backup); e != nil {
		return e
	}
	if e = restoreFile(d, "restore.json", receipt); e != nil {
		return e
	}
	tmp := ".verified-" + switchToken()
	if e = restoreFile(j, tmp, pending); e != nil {
		return e
	}
	if e = check(); e != nil {
		return e
	}
	for name, want := range map[string][]byte{"backup.json": backup, "restore.json": receipt, "restore-started.json": marker} {
		got, e := journalRead(d, name, true)
		if e != nil || !bytes.Equal(got, want) {
			return badRead
		}
	}
	last, e := journalRead(j, tmp, true)
	if e != nil || !bytes.Equal(last, pending) {
		return badRead
	}
	attempt, e := journalRead(j, "restore-attempt.json", true)
	if e != nil || !bytes.Equal(attempt, marker) {
		return badRead
	}
	if e = switchRename(j, tmp, "verified.json"); e != nil {
		return e
	}
	return j.Sync()
}
