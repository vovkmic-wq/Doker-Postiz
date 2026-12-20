package main

import (
	"bytes"
	"errors"
	"os"
	"os/exec"
	"strings"
	"testing"
)

func TestFencedCapture(t *testing.T) {
	const req = "echo WRITERS_STOPPED >&3; "
	const ack = "IFS= read -r -t 8 reply <&4 && [[ $reply == RELEASED ]] || exit 12; if read -r extra <&4; then exit 13; fi; "
	for _, tc := range []struct {
		name, script string
		calls        int
		ok           bool
	}{
		{"json", "read -r line; " + req + ack + "echo \"$line\"", 1, true},
		{"close_request", req + "exec 3>&-; " + ack + "exit 0", 1, true},
		{"no_request", "exit 0", 0, false},
		{"partial", "printf WRITERS_STOPPED >&3", 0, false},
		{"malformed", "echo PRIVATE >&3", 0, false},
		{"long", "printf '%256s' X >&3", 0, false},
		{"extra", "printf 'WRITERS_STOPPED\\nX' >&3; read -r line <&4", 0, false},
		{"repeat", req + ack + req + "exit 0", 1, false},
		{"exit_failure", req + ack + "exit 42", 1, false},
		{"reply_closed", "exec 4<&-; " + req + "sleep 0.05", 1, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			cmd := exec.Command("/bin/bash", "-c", tc.script)
			const json = "{\"key\":123}\n"
			cmd.Stdin = strings.NewReader(json)
			var output bytes.Buffer
			cmd.Stdout = &output
			calls := 0
			err := runFencedCapture(cmd, func() error { calls++; return nil })
			if (err == nil) != tc.ok || calls != tc.calls || cmd.ProcessState == nil || len(cmd.ExtraFiles) != 0 || err != nil && strings.Contains(err.Error(), "PRIVATE") {
				t.Fatal(err, calls)
			}
			if tc.name == "json" && output.String() != json {
				t.Fatal("JSON not preserved")
			}
		})
	}
}
func TestFencedCaptureFailureRestores(t *testing.T) {
	dir := t.TempDir()
	cmd := exec.Command("/bin/bash", "-c", "echo WRITERS_STOPPED >&3; if read -r line <&4; then exit 19; fi; sleep 0.05; touch restored")
	cmd.Dir = dir
	failure := errors.New("stop failed")
	if err := runFencedCapture(cmd, func() error { return failure }); !errors.Is(err, failure) {
		t.Fatal(err)
	}
	if _, err := os.Stat(dir + "/restored"); err != nil {
		t.Fatal(err)
	}
}
func TestFencedCaptureStart(t *testing.T) {
	cmd := exec.Command("/missing/private")
	if err := runFencedCapture(cmd, func() error { t.Fatal("unexpected callback"); return nil }); err == nil || strings.Contains(err.Error(), "private") {
		t.Fatal(err)
	}
	cmd = exec.Command("/bin/true")
	cmd.ExtraFiles = []*os.File{os.Stderr}
	if runFencedCapture(cmd, func() error { return nil }) == nil || cmd.Process != nil {
		t.Fatal("fd collision")
	}
}
