package main

import (
	"bytes"
	"errors"
	"news113/storage-scan/renewal"
	"os"
	"sync"
	"sync/atomic"
	"testing"
)

func TestRestoreOnce(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("requires root to verify VM file ownership")
	}
	for _, mode := range []string{"ok", "lost", "pressure", "partial", "pending", "race", "tamper", "generation", "stale", "existing", "swap", "job_swap", "crash"} {
		t.Run(mode, func(t *testing.T) {
			cp, v, _, _ := syntheticRecovery()
			must := func(e error) {
				t.Helper()
				if e != nil {
					t.Fatal(e)
				}
			}
			dir, e := os.MkdirTemp("/tmp", "once-")
			must(e)
			defer os.RemoveAll(dir)
			job, folder := dir+"/job", dir+"/"+cp
			must(os.Mkdir(job, 0700))
			must(os.Mkdir(folder, 0700))
			pending := canonical(document{"checkpoint": cp})
			must(os.WriteFile(job+"/pending.json", pending, 0600))
			prior := canonical(document{"checkpoint_id": "old", "verified_at": "2019-01-01T00:00:00Z"})
			if mode == "stale" {
				prior = v.Backup
			}
			if mode == "existing" {
				must(os.WriteFile(folder+"/restore.json", []byte("existing"), 0600))
			}
			if mode == "crash" {
				must(os.WriteFile(folder+"/restore-started.json", []byte("started"), 0600))
			}
			var calls, checks atomic.Int32
			run := func() ([]byte, error) {
				calls.Add(1)
				if _, e := os.Stat(folder + "/restore-started.json"); e != nil {
					return nil, e
				}
				switch mode {
				case "pressure":
					return nil, errors.Join(renewal.ErrRestorePressure, errors.New("private output"))
				case "lost":
					return nil, badRead
				case "partial":
					return []byte("{"), nil
				case "pending":
					if e := os.WriteFile(job+"/pending.json", []byte("changed"), 0600); e != nil {
						return nil, e
					}
				case "job_swap":
					if e := os.Rename(job, job+"-old"); e != nil {
						return nil, e
					}
					if e := os.Mkdir(job, 0700); e != nil {
						return nil, e
					}
					if e := os.WriteFile(job+"/pending.json", pending, 0600); e != nil {
						return nil, e
					}
				case "swap":
					if e := os.Rename(folder, folder+"-old"); e != nil {
						return nil, e
					}
					if e := os.Mkdir(folder, 0700); e != nil {
						return nil, e
					}
				}
				return canonical(document{"backup": string(v.Backup), "restore": string(v.Restore), "scope": "isolated_no_sender", "components": 14}), nil
			}
			check := func() error {
				n := checks.Add(1)
				if n == 4 && mode == "generation" {
					return badRead
				}
				if n == 4 && mode == "tamper" {
					return os.WriteFile(folder+"/backup.json", []byte("tampered"), 0600)
				}
				return nil
			}
			invoke := func() error { return restoreOnce(job, folder, cp, pending, v.Policy, prior, check, run) }
			var second error
			var wg sync.WaitGroup
			if mode == "race" {
				wg.Add(1)
				go func() { defer wg.Done(); second = invoke() }()
			}
			first := invoke()
			if mode == "pressure" && (first == nil || first.Error() != "RESTORE_RECONCILIATION_REQUIRED\nSTORAGE_RESTORE_RESOURCE_PRESSURE" || !errors.Is(first, renewal.ErrRestorePressure)) {
				t.Fatal(first)
			}
			if mode == "lost" && first != restoreUnknown {
				t.Fatal(first)
			}
			wg.Wait()
			if mode == "race" && (first == nil) == (second == nil) {
				t.Fatal(first, second)
			}
			success := mode == "ok" || mode == "race"
			if mode != "race" && (first == nil) != success {
				t.Fatal(first)
			}
			if invoke() == nil {
				t.Fatal("repeated")
			}
			want := int32(1)
			if mode == "existing" || mode == "crash" {
				want = 0
			}
			if calls.Load() != want {
				t.Fatal(calls.Load())
			}
			b, e := os.ReadFile(job + "/verified.json")
			if success && (e != nil || !bytes.Equal(b, pending)) || !success && !os.IsNotExist(e) {
				t.Fatal("invalid commit state")
			}
		})
	}
}
