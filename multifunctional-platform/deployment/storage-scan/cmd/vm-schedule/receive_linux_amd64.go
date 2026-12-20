package main

import (
	"bytes"

	"encoding/json"
	"fmt"
	"io"
	"news113/storage-scan/renewal"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

const archive = "/srv/news-ru-checkpoint-archive"
const policySHA = "45dff11a10e30f85ab1dcf9665557b18d527972b4d2c30d63e8f2538fa51d8c5"

var currentPaths = map[string]string{
	"cycle-pins": "pins/cycle-pins.json", "renewal": "pins/renewal.json", "backup": "pins/backup.json", "restore": "pins/restore.json",
	"boundary": "issuer-inputs/boundary.json", "owner-source": "issuer-inputs/owner-source.json", "owner-restored": "issuer-inputs/owner-restored.json", "plan": "issuer-inputs/recovery-plan.json", "context": "pins-trust/context.json",
}

func readStrict(root *os.Root, n string) ([]byte, error) {
	st, e := root.Lstat(n)
	if e != nil || !st.Mode().IsRegular() || st.Sys().(*syscall.Stat_t).Nlink != 1 {
		return nil, badRead
	}
	return readFile(root, n)
}
func sameSet(a, b map[string][]byte) bool {
	if len(a) != 9 || len(b) != 9 {
		return false
	}
	for k := range currentPaths {
		if len(a[k]) == 0 || !bytes.Equal(a[k], b[k]) {
			return false
		}
	}
	return true
}
func mountOK(path, uuid string) bool {
	out, e := exec.Command("/usr/bin/findmnt", "-no", "UUID", "-M", path).Output()
	return e == nil && strings.TrimSpace(string(out)) != "" && (uuid == "" || strings.TrimSpace(string(out)) == uuid)
}
func loadReceiver(root *os.Root) (renewal.Receiver, map[string][]byte, error) {
	var v renewal.Receiver
	files := map[string][]byte{}
	for k, n := range currentPaths {
		b, e := readStrict(root, n)
		if e != nil {
			return v, nil, e
		}
		files[k] = b
	}
	policy, e := readStrict(root, "admission/policy.json")
	var cfg struct {
		Mandate struct {
			Rules struct {
				Archive string `json:"archive_uuid"`
			}
		}
	}
	if e != nil || sum(policy) != policySHA || json.Unmarshal(policy, &cfg) != nil || cfg.Mandate.Rules.Archive == "" || !mountOK(archive, cfg.Mandate.Rules.Archive) || !mountOK(filepath.Dir(rootPath), "") {
		return v, nil, badRead
	}
	state, e := readStrict(root, statePath)
	if e != nil {
		return v, nil, e
	}
	v.Trust, e = trustState(state)
	if e != nil {
		return v, nil, e
	}
	pub := func(n string) []byte { raw, _ := readStrict(root, n); return key(raw) }
	v.Trust.Owner = pub("pins-trust/policy.pub.pem")
	v.Trust.Verifier = pub("pins-trust/verifier.pub.pem")
	v.Generation = pub("issuer-keys/owner-generation.pub.pem")
	v.Boundary = pub("issuer-keys/boundary.pub.pem")
	if sum(v.Trust.Owner) != "4c8aba79b666a5e7e635cb6858ef381c4b0909ceb32d97ec92b29715af12d3df" || sum(v.Trust.Verifier) != "a6c73ebd0cbddf212287773432a3e88a60fa7cb2e8140f1b4eb807ac966be616" || sum(v.Generation) != "bc590531dfda4935de815e6f0e90fabdc23d9a9c77a723e55cc2da15e45fde60" || sum(v.Boundary) != "5aa9ed774c160e26e57b4e40589a7ee382616e6c7c46c68a84dd0537c97c49b0" {
		return v, nil, badRead
	}
	v.Previous = renewal.Bundle{Manifest: files["cycle-pins"], Renewal: files["renewal"], Backup: files["backup"], Restore: files["restore"], Policy: policy}
	v.PriorPlan = files["plan"]
	return v, files, v.ValidateCurrent(files, time.Now().UTC())
}
func receive(inspect bool) error {
	root, e := os.OpenRoot(rootPath)
	if e != nil {
		return badRead
	}
	defer root.Close()
	v, old, e := loadReceiver(root)
	if e != nil {
		return e
	}
	if inspect {
		fmt.Println("VALIDATED", v.Trust.Sequence, len(old))
		return nil
	}
	body, e := io.ReadAll(io.LimitReader(os.Stdin, 65537))
	if e != nil || len(body) == 0 || len(body) > 65536 {
		return badRead
	}
	ack := func(state string, b []byte) error {
		return json.NewEncoder(os.Stdout).Encode(map[string]string{"state": state, "digest": sum(b)})
	}
	if renewal.MatchesCurrent(body, old) {
		return ack("already_present", old["cycle-pins"])
	}
	lock, e := os.OpenFile(jobs+"/observer-copy.lock", os.O_RDWR|syscall.O_NOFOLLOW, 0)
	if e != nil {
		return badRead
	}
	defer lock.Close()
	if syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB) != nil {
		return badRead
	}
	v, current, e := loadReceiver(root)
	if e != nil || !sameSet(current, old) {
		return badRead
	}
	prev := sum(v.Previous.Renewal)
	j, e := os.OpenRoot(jobs)
	if e != nil {
		return badRead
	}
	defer j.Close()
	valid, e := restored(j, prev, v.Trust.Sequence)
	if e != nil || !valid {
		return badRead
	}
	dir := jobs + "/job-" + prev
	if real, e := filepath.EvalSymlinks(dir); e != nil || real != dir {
		return badRead
	}
	job, e := os.OpenRoot(dir)
	if e != nil {
		return badRead
	}
	defer job.Close()
	v.Backup, e = readStrict(job, "inputs/backup.json")
	if e != nil {
		return e
	}
	v.Restore, e = readStrict(job, "inputs/restore.json")
	if e != nil {
		return e
	}
	f, e := v.Check(body, time.Now().UTC())
	if e != nil {
		return e
	}
	var cp struct {
		ID string `json:"checkpoint_id"`
	}
	if json.Unmarshal(v.Backup, &cp) != nil {
		return badRead
	}
	info, e := os.Lstat(archive + "/observer-" + cp.ID)
	if e != nil || !info.IsDir() {
		return badRead
	}
	d, e := job.Open(".")
	if e != nil {
		return badRead
	}
	defer d.Close()
	if e = renewal.StoreReceived(d, f); e != nil {
		return e
	}
	return ack("staged", f["cycle-pins"])
}
