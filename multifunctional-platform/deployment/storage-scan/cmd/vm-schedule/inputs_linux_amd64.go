package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"news113/storage-scan/renewal"
	"os"
	"syscall"
)

func vmPayload(prev string, seq int64, policy []byte) (map[string][]byte, string, error) {
	job := jobs + "/job-" + prev
	h, e := switchInputs([]string{job + "/verified.json", job + "/pending.json", job + "/archive-verified.json"})
	if e != nil {
		return nil, "", e
	}
	v := renewal.VMInput{Previous: prev, Sequence: seq, Verified: h[0], Pending: h[1], Report: h[2], Policy: policy}
	cp, e := v.Checkpoint()
	if e != nil {
		return nil, "", e
	}
	dir := jobs + "/" + cp
	files, e := switchInputs([]string{dir + "/package.json", dir + "/capture-result.json", dir + "/backup.json", dir + "/restore.json", archive + "/" + cp + "/capture.json"})
	if e != nil {
		return nil, "", e
	}
	v.Package, v.Result, v.Backup, v.Restore, v.Capture = files[0], files[1], files[2], files[3], files[4]
	if e = v.CheckRecordedCapture(); e != nil {
		return nil, "", e
	}
	out, e := v.Documents()
	return out, cp, e
}
func inputs(current bool) error {
	root, e := os.OpenRoot(rootPath)
	if e != nil {
		return badRead
	}
	defer root.Close()
	v, old, e := loadReceiver(root)
	if e != nil {
		return e
	}
	prev, seq := sum(v.Previous.Renewal), v.Trust.Sequence
	if current {
		ctx := switchObject(old["context"])
		prev, _ = ctx["previous_renewal_sha256"].(string)
		if !observerDigest.MatchString(prev) || ctx["previous_pins_sequence"] != json.Number(fmt.Sprint(seq-1)) {
			return badRead
		}
		seq--
	}
	job := jobs + "/job-" + prev
	if _, e = os.Lstat(job); errors.Is(e, os.ErrNotExist) && !current {
		fmt.Println("WAITING")
		return nil
	} else if e != nil {
		return badRead
	}
	payload, cp, e := vmPayload(prev, seq, v.Previous.Policy)
	if e != nil {
		return e
	}
	plan, e := parseObserver(v.Previous.Policy, payload["backup.json"])
	if e != nil {
		return e
	}
	d, e := switchDir(archive, false)
	if e != nil {
		return e
	}
	defer d.Close()
	if current {
		if !bytes.Equal(v.Previous.Backup, payload["backup.json"]) || !bytes.Equal(v.Previous.Restore, payload["restore.json"]) {
			return badRead
		}
		if e = observerFiles(d, cp, plan.Rows, true, nil, nil); e != nil {
			return e
		}
	} else {
		mid := observerMountID(d)
		src, e := observerOpen(d, cp, mid, os.O_RDONLY|syscall.O_DIRECTORY)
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
		_, files, err := loadReceiver(fresh)
		if err != nil || !sameSet(files, old) {
			return badRead
		}
		a, err := d.Stat()
		b, err2 := os.Stat(archive)
		if err != nil || err2 != nil || !os.SameFile(a, b) {
			return badRead
		}
		again, other, err := vmPayload(prev, seq, v.Previous.Policy)
		if err != nil || other != cp || len(again) != len(payload) {
			return badRead
		}
		for k, raw := range payload {
			if !bytes.Equal(raw, again[k]) {
				return badRead
			}
		}
		return nil
	}
	if e = recheck(); e != nil {
		return e
	}
	if current {
		j, e := switchDir(job, true)
		if e != nil {
			return e
		}
		defer j.Close()
		if e = checkInputDir(j, observerMountID(j), "inputs", nil, payload); e != nil {
			return e
		}
	} else if e = storeInputs(job, payload, recheck); e != nil {
		return e
	}
	var size int64
	for _, row := range plan.Rows {
		size += row.Size
	}
	return json.NewEncoder(os.Stdout).Encode(map[string]any{"checkpoint": cp, "components": len(plan.Rows), "bytes": size, "manifest": sum(payload["manifest.json"]), "documents": len(payload) - 1})
}
