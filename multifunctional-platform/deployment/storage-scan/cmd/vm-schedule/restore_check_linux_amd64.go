package main

import (
	"bytes"
	"encoding/json"
	"news113/storage-scan/renewal"
	"os"
)

func restoreCheck() error {
	root, e := os.OpenRoot(rootPath)
	if e != nil {
		return badRead
	}
	defer root.Close()
	r, old, e := loadReceiver(root)
	if e != nil {
		return e
	}
	cp, _ := switchObject(r.Previous.Backup)["checkpoint_id"].(string)
	prev, _ := switchObject(old["context"])["previous_renewal_sha256"].(string)
	if !cpName.MatchString(cp) || !observerDigest.MatchString(prev) {
		return badRead
	}
	folder, job := jobs+"/"+cp, jobs+"/job-"+prev
	paths := []string{job + "/pending.json", folder + "/package.json", folder + "/capture-result.json", archive + "/" + cp + "/capture.json"}
	files, e := switchInputs(paths)
	if e != nil {
		return e
	}
	v := renewal.VMInput{Policy: r.Previous.Policy, Pending: files[0], Package: files[1], Result: files[2], Capture: files[3]}
	if switchObject(v.Pending)["checkpoint"] != cp {
		return badRead
	}
	uuid, e := checkpointRun("/usr/bin/findmnt", "-n", "-o", "UUID", "--mountpoint", archive, "-t", "ext4")
	if e != nil {
		return badRead
	}
	request, e := v.RestoreRequest(uuid)
	if e != nil {
		return e
	}
	if _, _, e = verifyInputs(r, "", true); e != nil {
		return e
	}
	again, e := switchInputs(paths)
	if e != nil {
		return e
	}
	for i, b := range files {
		if !bytes.Equal(b, again[i]) {
			return badRead
		}
	}
	_, now, e := loadReceiver(root)
	if e != nil || !sameSet(now, old) {
		return badRead
	}
	return json.NewEncoder(os.Stdout).Encode(map[string]any{"checkpoint": cp, "request_sha256": sum(request), "bytes": len(request), "restore_performed": false})
}
