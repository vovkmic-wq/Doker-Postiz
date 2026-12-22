package main

import (
	"bytes"
	"errors"
	"news113/storage-scan/renewal"
	"os"
	"strings"
	"testing"
)

func TestPriorRestoreStopped(t *testing.T) {
	for _, mode := range []string{"inactive", "failed", "active", "pid", "job", "docker", "label", "failed-read"} {
		t.Run(mode, func(t *testing.T) {
			run := func(path string, args ...string) (string, error) {
				if path == "/usr/bin/systemctl" {
					data := "ActiveState=failed\nLoadState=loaded\nMainPID=0\nControlPID=0\nJob="
					switch mode {
					case "failed-read":
						return "", badRead
					case "inactive", "active":
						return strings.Replace(data, "failed", mode, 1), nil
					case "pid":
						return strings.Replace(data, "MainPID=0", "MainPID=42", 1), nil
					case "job":
						return data + "12", nil
					}
					return data, nil
				}
				if mode == "docker" || mode == "label" && strings.HasPrefix(args[len(args)-1], "label=") {
					return "abc", nil
				}
				return "", nil
			}
			if (priorRestoreStopped(run) == nil) != (mode == "failed" || mode == "inactive") {
				t.Fatal(mode)
			}
		})
	}
}

func TestRestoreRecheck(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("requires root to verify VM file ownership")
	}
	for _, mode := range []string{"ok", "failed", "pressure", "missing", "changed", "partial", "pending", "temporary", "swapped", "stale", "mismatch", "unknown", "result"} {
		t.Run(mode, func(t *testing.T) {
			cp, v, _, _ := syntheticRecovery()
			must := func(e error) {
				t.Helper()
				if e != nil {
					t.Fatal(e)
				}
			}
			base, e := os.MkdirTemp("/tmp", "recheck-")
			must(e)
			defer os.RemoveAll(base)
			dir, job := base+"/"+cp, base+"/job"
			must(os.Mkdir(dir, 0700))
			must(os.Mkdir(job, 0700))
			pending := canonical(document{"checkpoint": cp})
			marker := canonical(document{"checkpoint": cp, "state": "started"})
			write := func(path string, b []byte) { must(os.WriteFile(path, b, 0600)) }
			write(job+"/pending.json", pending)
			write(job+"/restore-attempt.json", marker)
			if mode != "missing" {
				write(dir+"/restore-started.json", marker)
			}
			switch mode {
			case "changed":
				write(job+"/restore-attempt.json", pending)
			case "partial":
				write(dir+"/backup.json", v.Backup)
			case "pending":
				write(job+"/pending.json", marker)
			case "temporary":
				write(job+"/.verified-xyz", pending)
			case "unknown":
				write(dir+"/restore-recheck-started.json", marker)
			case "result":
				write(dir+"/restore-result.json", marker)
			}
			prior := canonical(document{"checkpoint_id": "old", "verified_at": "2019-01-01T00:00:00Z"})
			if mode == "stale" {
				prior = v.Backup
			}
			calls := 0
			run := func() ([]byte, error) {
				calls++
				for _, path := range []string{job + "/restore-recheck-attempt.json", dir + "/restore-recheck-started.json"} {
					b, e := os.ReadFile(path)
					must(e)
					if !bytes.Equal(b, pending) {
						t.Fatal("unarmed")
					}
				}
				if mode == "failed" {
					return nil, errors.New("private output")
				}
				if mode == "pressure" {
					return nil, errors.Join(errors.New("private output"), renewal.ErrRestorePressure)
				}
				if mode == "swapped" {
					write(dir+"/restore-recheck-started.json", marker)
				}
				return canonical(document{"backup": string(v.Backup), "restore": string(v.Restore), "scope": "isolated_no_sender", "components": 14}), nil
			}
			check := func() error {
				if mode == "mismatch" {
					return badRead
				}
				return nil
			}
			invoke := func(probe bool) error {
				return restoreAttempt(job, dir, cp, pending, v.Policy, prior, check, run, &restoreRetry{probe: probe, record: pending})
			}
			allowed := mode == "ok" || mode == "failed" || mode == "pressure" || mode == "swapped" || mode == "stale"
			if (invoke(true) == nil) != allowed || calls != 0 || !switchAbsent(job+"/restore-recheck-attempt.json") {
				t.Fatal("probe")
			}
			first := invoke(false)
			if (first == nil) != (mode == "ok") || invoke(false) == nil || calls > 1 || (calls == 1) != allowed {
				t.Fatal(first, calls)
			}
			if mode == "pressure" || mode == "failed" {
				want := restoreUnknown.Error()
				if mode == "pressure" {
					want += "\nSTORAGE_RESTORE_RESOURCE_PRESSURE"
				}
				if first.Error() != want {
					t.Fatal(first)
				}
				b, e := os.ReadFile(job + "/restore-recheck-outcome.json")
				must(e)
				if strings.Contains(first.Error()+string(b), "private output") {
					t.Fatal("raw output leaked")
				}
			}
			if mode == "ok" {
				for path, want := range map[string][]byte{job + "/verified.json": pending, job + "/restore-attempt.json": marker, dir + "/restore-started.json": marker, dir + "/backup.json": v.Backup, dir + "/restore.json": v.Restore} {
					b, e := os.ReadFile(path)
					must(e)
					if !bytes.Equal(b, want) {
						t.Fatal(path)
					}
				}
			} else if !switchAbsent(job + "/verified.json") {
				t.Fatal("false success")
			}
		})
	}
}
