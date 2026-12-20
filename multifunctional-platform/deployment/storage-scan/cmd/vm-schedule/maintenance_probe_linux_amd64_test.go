package main

import (
	"errors"
	"strconv"
	"strings"
	"testing"
)

func TestMaintenanceProbe(t *testing.T) {
	const idle = "LoadState=loaded\nMainPID=0\nControlPID=0\nActiveState=failed\nJob=\n"
	const active = "ActiveState=activating\nType=oneshot\nMainPID=103"
	const after = "sysinit.target news113-full-checkpoint.service\n"
	const listing = "9 news113-sender-preflight.service start waiting\n"
	const props = " -p ActiveState,MainPID,ControlPID,Job,LoadState"
	const show = "/usr/bin/systemctl show "
	type call struct{ cmd, result string }
	normal := []call{
		{show + "news113-pg-drill.service" + props, idle},
		{show + "news113-sender-preflight.service" + props, idle[:len(idle)-1] + "9\n"},
		{show + "news113-sender-preflight.service -p After --value", after},
		{show + "news113-full-checkpoint.service -p Type,ActiveState,MainPID", active},
		{"/usr/bin/systemctl list-jobs --no-pager --no-legend --plain --full", listing},
		{show + "news113-storage-compatibility.service" + props, strings.Replace(idle, "failed", "inactive", 1)},
		{"/usr/bin/docker ps -q --filter name=news-pg-drill-", ""},
	}
	check := func(seq []call, fail int, want string, limit int) {
		t.Helper()
		n := 0
		err := maintenanceProbe(func(cmd string, args ...string) (string, error) {
			got := cmd + " " + strings.Join(args, " ")
			if n >= len(seq) || seq[n].cmd != got {
				t.Fatal(n, got)
			}
			n++
			if n-1 == fail {
				return "", errors.New("command failed")
			}
			return seq[n-1].result, nil
		}, 103)
		if n != limit || want == "" && err != nil || want != "" && (err == nil || err.Error() != want) {
			t.Fatal(n, limit, err, want)
		}
	}
	check(normal, -1, "", len(normal))
	check([]call{normal[0], {normal[1].cmd, idle}, normal[5], normal[6]}, -1, "", 4)
	for i := range normal {
		want := "MAINTENANCE_BUSY"
		if i == 6 {
			want = "RESTORE_ACTIVE"
		}
		t.Run("command"+strconv.Itoa(i), func(t *testing.T) { check(normal, i, want, i+1) })
	}
	for _, tc := range []struct {
		idx int
		out string
	}{
		{0, ""}, {0, idle + "Job=\n"}, {0, idle + "Other=x\n"}, {0, idle + "\n"}, {0, strings.Replace(idle, "Job=", "Job", 1)},
		{1, strings.Replace(idle, "Job=", "Job=0", 1)}, {1, strings.Replace(idle, "Job=", "Job=a", 1)},
		{2, "bad\n" + after}, {3, active + "\nType=oneshot"}, {4, listing + listing},
		{5, strings.Replace(idle, "failed", "active", 1)}, {6, "abc123\n"},
	} {
		seq := append([]call(nil), normal...)
		seq[tc.idx].result = tc.out
		want := "MAINTENANCE_BUSY"
		if tc.idx == 6 {
			want = "RESTORE_ACTIVE"
		}
		check(seq, -1, want, tc.idx+1)
	}
}
