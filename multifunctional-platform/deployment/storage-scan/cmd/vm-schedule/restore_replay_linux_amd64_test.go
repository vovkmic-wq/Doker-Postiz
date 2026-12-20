package main

import (
	"bytes"
	"encoding/json"
	"os"
	"testing"
)

// Opt-in replay uses only receipt bytes, never invokes a restore engine.
func TestVMRestoreReplay(t *testing.T) {
	if os.Getenv("NEWS113_REPLAY_RECEIPTS") != "1" {
		t.Skip("requires VM113 mounted historical receipts")
	}
	must := func(e error) {
		t.Helper()
		if e != nil {
			t.Fatal(e)
		}
	}
	root, e := os.OpenRoot(rootPath)
	must(e)
	defer root.Close()
	r, old, e := loadReceiver(root)
	must(e)
	v, _, e := verifyInputs(r, "", true)
	must(e)
	cp, _ := switchObject(v.Backup)["checkpoint_id"].(string)
	previous, _ := switchObject(old["context"])["previous_renewal_sha256"].(string)
	if !observerDigest.MatchString(previous) || !cpName.MatchString(cp) {
		t.Fatal("unbound checkpoint")
	}
	pending, e := readSwitchPath(jobs + "/job-" + previous + "/pending.json")
	must(e)
	temp, e := os.MkdirTemp("/tmp", "news113-replay-")
	must(e)
	defer os.RemoveAll(temp)
	job, folder := temp+"/job", temp+"/"+cp
	must(os.Mkdir(job, 0700))
	must(os.Mkdir(folder, 0700))
	must(os.WriteFile(job+"/pending.json", pending, 0600))
	payload, e := json.Marshal(map[string]any{"backup": string(v.Backup), "restore": string(v.Restore), "scope": "isolated_no_sender", "components": 14})
	must(e)
	calls := 0
	replay := func() error {
		return restoreOnce(job, folder, cp, pending, v.Policy, []byte(`{"checkpoint_id":"fixture","verified_at":"2000-01-01T00:00:00Z"}`), func() error {
			_, updated, e := loadReceiver(root)
			if e != nil || !sameSet(old, updated) {
				return badRead
			}
			return nil
		}, func() ([]byte, error) { calls++; return payload, nil })
	}
	must(replay())
	if replay() == nil || calls != 1 {
		t.Fatal("replay guard failed")
	}
	for path, want := range map[string][]byte{folder + "/backup.json": v.Backup, folder + "/restore.json": v.Restore, job + "/verified.json": pending} {
		got, e := os.ReadFile(path)
		must(e)
		if !bytes.Equal(got, want) {
			t.Fatal("readback mismatch")
		}
	}
	t.Log("verified isolated receipt replay", cp, "calls", calls)
}
