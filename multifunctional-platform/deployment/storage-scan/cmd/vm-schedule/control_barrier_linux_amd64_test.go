package main

import (
	"bytes"
	"errors"
	"os"
	"os/exec"
	"strings"
	"sync"
	"testing"
	"time"
)

const barrierRelease = "IFS= read -r line && [[ $line == WRITERS_STOPPED ]] || exit 8; echo RELEASED; "

func TestControlBarrier(t *testing.T) {
	const pause = "echo PAUSED 23; "
	const ack = barrierRelease + "IFS= read -r line && [[ $line == WRITERS_RESTORED ]] || exit 9; "
	const good = pause + ack + "echo RESUMED 11 24"
	limits := barrierLimits{2 * time.Second, 2 * time.Second, 2 * time.Second, time.Second}
	for _, tc := range []struct {
		name, body string
		calls      int
		success    bool
	}{
		{"ok", good, 1, true}, {"stderr", "echo PRIVATE >&2; " + good, 1, true},
		{"nonzero", good + "; exit 42", 1, false}, {"trailing", good + "; echo BAD", 1, false},
		{"partial", "printf 'PAUSED 23'", 0, false}, {"overflow", "echo PAUSED 9223372036854775808", 0, false},
		{"negative", "echo PAUSED -1", 0, false}, {"zero", "echo PAUSED 0", 0, false},
		{"extra", "echo PAUSED 9 extra", 0, false}, {"early_eof", "exit 0", 0, false},
		{"long", "printf '%200s' PRIVATE", 0, false}, {"malformed", "echo PRIVATE", 0, false},
		{"resume_zero", pause + ack + "echo RESUMED 0 2", 1, false},
		{"wrong_count", pause + ack + "echo RESUMED 12 24", 1, false},
		{"same_revision", pause + ack + "echo RESUMED 11 23", 1, false},
		{"older_revision", pause + ack + "echo RESUMED 11 22", 1, false},
		{"release_eof", pause + "read -r line; exit 0", 1, false},
		{"release_extra", pause + "read -r line; echo RELEASED 1; read -r line", 1, false},
		{"resume_negative", pause + ack + "echo RESUMED 2 -1", 1, false},
		{"resume_eof", pause + ack + "exit 0", 1, false}, {"resume_partial", pause + ack + "printf 'RESUMED 1 1'", 1, false},
		{"resume_oversize", pause + ack + "printf '%200s' PRIVATE", 1, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			cmd := exec.Command("/bin/bash", "-c", tc.body)
			var leaked bytes.Buffer
			cmd.Stderr = &leaked
			calls := 0
			e := runControlBarrier(cmd, 11, func(n int64, alive func() bool, stopped func() error) error {
				calls++
				if n != 23 || !alive() {
					t.Fatal("not paused")
				}
				return stopped()
			}, limits)
			if (e == nil) != tc.success || calls != tc.calls || leaked.Len() != 0 || e != nil && strings.Contains(e.Error(), "PRIVATE") || cmd.ProcessState == nil {
				t.Fatal(e, calls, leaked.Len())
			}
		})
	}
	if e := withControlBarrier(exec.Command("/missing/private"), 11, func(int64, func() bool, func() error) error { return nil }); e == nil || strings.Contains(e.Error(), "private") {
		t.Fatal(e)
	}
}
func TestControlBarrierAbort(t *testing.T) {
	for _, mode := range []string{"callback", "dead", "premature", "stdin_closed", "paused_timeout", "resume_timeout", "exit_timeout", "forced_stop", "success_race", "release_timeout", "skip", "double", "ignore", "abort_after_release"} {
		t.Run(mode, func(t *testing.T) {
			tmp := t.TempDir()
			body := "echo PAUSED 1; "
			tail := "if IFS= read -r msg; then echo received > ack; fi"
			limits := barrierLimits{2 * time.Second, 2 * time.Second, 2 * time.Second, time.Second}
			switch mode {
			case "dead":
				tail = "while [[ ! -e go ]]; do :; done; exit 0"
			case "premature":
				body += "while [[ ! -e go ]]; do :; done; echo RESUMED 1 2; "
			case "stdin_closed":
				tail = "while [[ ! -e go ]]; do :; done; exec 0<&-; exit 0"
			case "paused_timeout":
				body = ""
				limits.pause = 100 * time.Millisecond
			case "resume_timeout":
				tail = barrierRelease + "read -r msg; exec /bin/sleep 0.3"
				limits.resume = 100 * time.Millisecond
			case "release_timeout":
				tail = "read -r msg; exec /bin/sleep 0.3"
				limits.resume = 100 * time.Millisecond
			case "double", "abort_after_release":
				body += barrierRelease
			case "ignore":
				body += "read -r msg; echo INVALID; "
			case "exit_timeout":
				tail = barrierRelease + "read -r msg; echo RESUMED 11 2; exec 1>&-; exec /bin/sleep 0.3"
				limits.exit = 100 * time.Millisecond
			case "forced_stop":
				tail = "exec /bin/sleep 60"
				limits.abort = 100 * time.Millisecond
			case "success_race":
				tail = barrierRelease + "read -r msg; echo RESUMED 11 2"
			}
			cmd := exec.Command("/bin/bash", "-c", body+tail)
			cmd.Dir = tmp
			abort := errors.New("capture aborted")
			var wg sync.WaitGroup
			stop := make(chan struct{})
			e := runControlBarrier(cmd, 11, func(_ int64, alive func() bool, stopped func() error) error {
				switch mode {
				case "skip":
					return nil
				case "ignore":
					if stopped() == nil {
						t.Fatal("invalid release")
					}
					return nil
				case "double", "abort_after_release":
					if err := stopped(); err != nil {
						t.Fatal(err)
					}
					if mode == "abort_after_release" {
						return abort
					}
					if stopped() == nil {
						t.Fatal("repeat release")
					}
					return nil
				case "callback", "forced_stop":
					return abort
				case "dead", "premature", "stdin_closed":
					if err := os.WriteFile(tmp+"/go", nil, 0600); err != nil {
						t.Fatal(err)
					}
					until := time.Now().Add(time.Second)
					for alive() && time.Now().Before(until) {
						time.Sleep(time.Millisecond)
					}
					if alive() {
						t.Fatal("late child loss undetected")
					}
				case "success_race":
					if err := stopped(); err != nil {
						return err
					}
					wg.Add(1)
					go func() {
						defer wg.Done()
						for {
							select {
							case <-stop:
								return
							default:
								alive()
							}
						}
					}()
					return nil
				}
				return stopped()
			}, limits)
			close(stop)
			wg.Wait()
			if cmd.ProcessState == nil {
				t.Fatal("process not reaped")
			}
			if mode == "success_race" {
				if e != nil {
					t.Fatal(e)
				}
				return
			}
			if e == nil {
				t.Fatal("unexpected success")
			}
			if mode == "callback" && !errors.Is(e, abort) {
				t.Fatal(e)
			}
			if strings.HasSuffix(mode, "timeout") && !strings.HasSuffix(e.Error(), "_TIMEOUT") {
				t.Fatal(e)
			}
			if mode == "forced_stop" && e.Error() != "CONTROL_BARRIER_ABORT_TIMEOUT" {
				t.Fatal(e)
			}
			if _, err := os.Stat(tmp + "/ack"); !errors.Is(err, os.ErrNotExist) {
				t.Fatal("unexpected confirmation")
			}
		})
	}
}
