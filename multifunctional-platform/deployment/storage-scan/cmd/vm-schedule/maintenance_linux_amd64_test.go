package main

import (
	"maps"
	"testing"
)

func TestMaintenanceClear(t *testing.T) {
	const name = "news113-pg-drill"
	const after = "sysinit.target\tnews113-full-checkpoint.service network.target"
	const row = "  123\tnews113-pg-drill.service  start  waiting\r\n"
	const jobs = "JOB UNIT TYPE STATE\n122 other.service start running\n" + row + "124 alternate-news113-pg-drill.service start waiting\n"
	state := map[string]string{"LoadState": "loaded", "ActiveState": "failed", "MainPID": "0", "ControlPID": "0", "Job": "123"}
	own := map[string]string{"Type": "oneshot", "ActiveState": "activating", "MainPID": "42"}
	for _, active := range []string{"inactive", "failed"} {
		s := maps.Clone(state)
		s["ActiveState"] = active
		if !maintenanceClear(name, s, own, after, jobs, 42) {
			t.Fatal("valid ordered job", active)
		}
		s["Job"] = ""
		if !maintenanceClear(name, s, nil, "", "", 42) {
			t.Fatal("idle", active)
		}
	}
	for k, v := range map[string]string{"LoadState": "not-found", "ActiveState": "active", "MainPID": "1", "ControlPID": "1", "Job": " "} {
		for _, job := range []string{"", "123"} {
			s := maps.Clone(state)
			s["Job"] = job
			delete(s, k)
			if maintenanceClear(name, s, own, after, jobs, 42) {
				t.Fatal("missing", k)
			}
			s[k] = v
			if maintenanceClear(name, s, own, after, jobs, 42) {
				t.Fatal("wrong", k)
			}
		}
	}
	for k, v := range map[string]string{"Type": "simple", "ActiveState": "active", "MainPID": "042"} {
		o := maps.Clone(own)
		delete(o, k)
		if maintenanceClear(name, state, o, after, jobs, 42) {
			t.Fatal("own missing", k)
		}
		o[k] = v
		if maintenanceClear(name, state, o, after, jobs, 42) {
			t.Fatal("own wrong", k)
		}
	}
	for _, bad := range []string{"", "other-news113-full-checkpoint.service", "news113-full-checkpoint.service.extra"} {
		if maintenanceClear(name, state, own, bad, jobs, 42) {
			t.Fatal("after", bad)
		}
	}
	for _, bad := range []string{"", row + row, row + "999 news113-pg-drill.service stop waiting", "124 news113-pg-drill.service start waiting", "123 news113-pg-drill.service stop waiting", "123 news113-pg-drill.service start running", "123 news113-pg-drill.service start waiting extra", "123 other-news113-pg-drill.service start waiting", "news113-pg-drill.service", "123 news113-pg-drill.service start"} {
		if maintenanceClear(name, state, own, after, bad, 42) {
			t.Fatal("job", bad)
		}
	}
	if maintenanceClear(name, state, own, after, jobs, 43) {
		t.Fatal("other pid")
	}
}
