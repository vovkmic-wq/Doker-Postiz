package main

import (
	"bytes"
	"errors"
	"news113/storage-scan/renewal"
	"os"
	"strconv"
	"testing"
)

func TestVerifyWrite(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("requires root to verify VM file ownership")
	}
	for _, mode := range []string{"new", "repeat", "changed", "race", "tamper", "job_swap", "link", "hardlink", "mode", "recheck", "repeat_recheck"} {
		t.Run(mode, func(t *testing.T) {
			must := func(e error) {
				t.Helper()
				if e != nil {
					t.Fatal(e)
				}
			}
			dir, e := os.MkdirTemp("/tmp", "verify-job-")
			must(e)
			defer os.RemoveAll(dir)
			job := dir + "/job"
			must(os.Mkdir(job, 0700))
			target := job + "/archive-verified.json"
			raw := []byte(`{"state":"verified"}`)
			pass := func() error { return nil }
			switch mode {
			case "repeat", "repeat_recheck", "changed", "link", "hardlink", "mode":
				must(verifyWrite(job, raw, pass))
			}
			switch mode {
			case "changed":
				must(os.WriteFile(target, []byte("original"), 0600))
			case "link":
				must(os.Rename(target, dir+"/file"))
				must(os.Symlink(dir+"/file", target))
			case "hardlink":
				must(os.Link(target, dir+"/file"))
			case "mode":
				must(os.Chmod(target, 0644))
			}
			check := func() error {
				switch mode {
				case "job_swap":
					must(os.Rename(job, dir+"/other"))
					must(os.Mkdir(job, 0700))
				case "recheck", "repeat_recheck":
					return errors.New("generation changed")
				case "race":
					must(os.WriteFile(target, []byte("original"), 0600))
				case "tamper":
					items, e := os.ReadDir(job)
					must(e)
					must(os.WriteFile(job+"/"+items[0].Name(), []byte("modified"), 0600))
				}
				return nil
			}
			before, _ := os.Stat(target)
			err := verifyWrite(job, raw, check)
			switch mode {
			case "new", "repeat":
				must(err)
				b, e := os.ReadFile(target)
				must(e)
				if !bytes.Equal(b, raw) {
					t.Fatal("data")
				}
				st, e := os.Stat(target)
				must(e)
				if st.Mode().Perm() != 0600 || before != nil && !os.SameFile(before, st) {
					t.Fatal("replaced")
				}
			default:
				if err == nil {
					t.Fatal("accepted")
				}
				if mode == "race" || mode == "changed" {
					data, e := os.ReadFile(target)
					must(e)
					if string(data) != "original" {
						t.Fatal("overwritten")
					}
				}
				if (mode == "job_swap" || mode == "recheck" || mode == "tamper") && !switchAbsent(target) {
					t.Fatal("premature publication")
				}
			}
		})
	}
}
func syntheticRecovery() (string, renewal.VMInput, document, document) {
	cp := "news-vm113-111122223333"
	const instance = "news-ru-production-vm113"
	ids := []string{}
	rows, results := []document{}, []document{}
	for i := 0; i < 14; i++ {
		name := "db" + strconv.Itoa(i)
		ids = append(ids, name)
		rows = append(rows, document{"component_id": name, "artifact": name + ".dump", "byte_length": 12, "sha256": digest(nil), "source_fingerprint_sha256": digest([]byte(name))})
		results = append(results, document{"component_id": name, "restored_fingerprint_sha256": digest([]byte(name))})
	}
	a := document{"schema": "storage-backup-receipt-v1", "instance_id": instance, "profile": "news", "checkpoint_id": cp, "verified_at": "2020-01-01T00:00:00Z", "state": "verified", "components": rows}
	z := document{"schema": "storage-restore-receipt-v1", "instance_id": instance, "profile": "news", "checkpoint_id": cp, "verified_at": "2020-01-01T00:00:01Z", "state": "passed", "isolated": true, "paused": true, "components": results, "backup_receipt_sha256": digest(canonical(a))}
	v := renewal.VMInput{Previous: digest(nil), Sequence: 20, Backup: canonical(a), Restore: canonical(z), Capture: []byte("capture"), Policy: canonical(document{"schema": "storage-policy-v4", "instance_id": instance, "profile": "news", "mandate": document{"components": ids}})}
	return cp, v, a, z
}
func TestVerifyRecord(t *testing.T) {
	cp, v, a, z := syntheticRecovery()
	b, e := verifyRecord(v, cp)
	if e != nil || switchObject(b)["capture"] != digest(v.Capture) {
		t.Fatal(e)
	}
	if _, e = verifyRecord(v, "news-vm113-000000000000"); e == nil {
		t.Fatal("foreign checkpoint")
	}
	if newerBackup(v.Backup, v.Backup) {
		t.Fatal("same backup")
	}
	a["checkpoint_id"] = "news-vm113-000000000001"
	if newerBackup(v.Backup, canonical(a)) {
		t.Fatal("stale")
	}
	a["verified_at"] = "2020-01-01T00:00:01Z"
	if !newerBackup(v.Backup, canonical(a)) {
		t.Fatal("later")
	}
	z["isolated"] = false
	v.Restore = canonical(z)
	if _, e = verifyRecord(v, cp); e == nil {
		t.Fatal("not isolated")
	}
}
