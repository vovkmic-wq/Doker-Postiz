package main

import (
	"bufio"
	"errors"
	"io"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"
)

// Only constructed after independent readback. A failed capture remains failed.
type safeCaptureAbort struct {
	cause          error
	untouched      bool
	partialResumed bool
}

func (a *safeCaptureAbort) Error() string { return a.cause.Error() }
func (a *safeCaptureAbort) Unwrap() error { return a.cause }

type barrierLimits struct{ pause, resume, exit, abort time.Duration }

// capture calls stopped synchronously once all writers have stopped, and
// returns success only after restoring them.
func withControlBarrier(cmd *exec.Cmd, expectedRSS int, capture func(revision int64, alive func() bool, stopped func() error) error) error {
	return runControlBarrier(cmd, expectedRSS, capture, barrierLimits{145 * time.Second, 30 * time.Second, 90 * time.Second, 155 * time.Second})
}

// A partial line, noncanonical number or an overlong line is never an ACK.
func barrierLine(out *os.File, reader *bufio.Reader, phase string, count int, timeout time.Duration) ([]int64, error) {
	if out.SetReadDeadline(time.Now().Add(timeout)) != nil {
		return nil, errors.New("CONTROL_BARRIER_PIPE")
	}
	b, e := reader.ReadSlice('\n')
	if e != nil {
		if errors.Is(e, os.ErrDeadlineExceeded) {
			return nil, errors.New("CONTROL_BARRIER_" + phase + "_TIMEOUT")
		}
		return nil, errors.New("CONTROL_BARRIER_" + phase + "_INVALID")
	}
	fields := strings.Split(string(b[:len(b)-1]), " ")
	invalid := errors.New("CONTROL_BARRIER_" + phase + "_INVALID")
	if len(fields) != count+1 || fields[0] != phase {
		return nil, invalid
	}
	values := make([]int64, count)
	for i, s := range fields[1:] {
		n, e := strconv.ParseInt(s, 10, 64)
		if e != nil || n <= 0 || strconv.FormatInt(n, 10) != s {
			return nil, invalid
		}
		values[i] = n
	}
	return values, nil
}

// During capture the child must be silent and keep both pipes open.
// poll(2) also reports HUP/ERR when the process has closed either end.
func barrierQuiet(in, out *os.File) bool {
	type pollfd struct {
		fd              int32
		events, revents int16
	}
	var fds [2]pollfd
	rc, e := in.SyscallConn()
	if e != nil {
		return false
	}
	wc, e := out.SyscallConn()
	if e != nil {
		return false
	}
	ok := false
	err := rc.Control(func(write uintptr) {
		_ = wc.Control(func(read uintptr) {
			fds[0] = pollfd{fd: int32(write)}
			fds[1] = pollfd{fd: int32(read), events: 1}
			n, _, errno := syscall.Syscall(syscall.SYS_POLL, uintptr(unsafe.Pointer(&fds[0])), 2, 0)
			ok = n == 0 && errno == 0
		})
	})
	return err == nil && ok
}

func runControlBarrier(cmd *exec.Cmd, expectedRSS int, capture func(int64, func() bool, func() error) error, t barrierLimits) (err error) {
	bad := errors.New("CONTROL_BARRIER_START_FAILED")
	if expectedRSS <= 0 || cmd == nil || capture == nil || cmd.Stdin != nil || cmd.Stdout != nil || cmd.Process != nil {
		return bad
	}
	// Separate parent-owned pipes let Wait run concurrently without closing
	// unread output, and a descendant inheriting stdout cannot stall Wait.
	childIn, in, e := os.Pipe()
	if e != nil {
		return bad
	}
	defer in.Close()
	defer childIn.Close()
	out, childOut, e := os.Pipe()
	if e != nil {
		return bad
	}
	defer out.Close()
	defer childOut.Close()
	cmd.Stdin, cmd.Stdout, cmd.Stderr = childIn, childOut, nil
	if cmd.Start() != nil {
		return bad
	}
	childIn.Close()
	childOut.Close()
	done := make(chan struct{})
	var exitErr error
	go func() { exitErr = cmd.Wait(); close(done) }()
	defer func() {
		in.Close()
		out.Close()
		select {
		case <-done:
		case <-time.After(t.abort):
			_ = cmd.Process.Kill()
			<-done
			err = errors.New("CONTROL_BARRIER_ABORT_TIMEOUT")
		}
	}()
	// Bound both the protocol and the amount of output retained by the parent.
	reader := bufio.NewReaderSize(out, 80)
	rev, e := barrierLine(out, reader, "PAUSED", 1, t.pause)
	if e != nil {
		return e
	}
	if reader.Buffered() != 0 {
		return errors.New("CONTROL_BARRIER_UNEXPECTED_OUTPUT")
	}
	alive := func() bool {
		select {
		case <-done:
			return false
		default:
		}
		return barrierQuiet(in, out) && cmd.Process.Signal(syscall.Signal(0)) == nil
	}
	lost := errors.New("CONTROL_BARRIER_LOST")
	if !alive() {
		return lost
	}
	// Only one caller can perform the release handshake. A duplicate poisons
	// the exchange even when the callback ignores its error.
	var stage atomic.Int32
	invalid := errors.New("CONTROL_BARRIER_STOP_SEQUENCE")
	stopped := func() error {
		if !stage.CompareAndSwap(0, 1) {
			stage.Store(-1)
			return invalid
		}
		if !alive() {
			return lost
		}
		if _, err := io.WriteString(in, "WRITERS_STOPPED\n"); err != nil {
			return lost
		}
		// Allow the bounded database release, reconnect and snapshot.
		if _, err := barrierLine(out, reader, "RELEASED", 0, t.resume); err != nil {
			return err
		}
		if reader.Buffered() != 0 || !alive() || !stage.CompareAndSwap(1, 2) {
			return invalid
		}
		return nil
	}
	message := "WRITERS_RESTORED"
	want := int32(2)
	captureErr := capture(rev[0], alive, stopped)
	if captureErr != nil {
		defer func() { err = errors.Join(captureErr, err) }()
		abort, ok := captureErr.(*safeCaptureAbort)
		if !ok {
			stage.Store(-1)
			return nil
		}
		if abort.untouched {
			want = 0
			message = "WRITERS_UNTOUCHED"
		} else if stage.Load() == 0 {
			want = 0
			message = "WRITERS_RECOVERED"
		}
	}
	if !stage.CompareAndSwap(want, 3) {
		stage.Store(-1)
		return invalid
	}
	if !alive() {
		return lost
	}
	if _, e = io.WriteString(in, message+"\n"); e != nil {
		return lost
	}
	in.Close()
	resumed, e := barrierLine(out, reader, "RESUMED", 2, t.resume)
	if e != nil {
		return e
	}
	if resumed[0] != int64(expectedRSS) || resumed[1] <= rev[0] {
		return errors.New("CONTROL_BARRIER_RESUMED_INVALID")
	}
	deadline := time.Now().Add(t.exit)
	if out.SetReadDeadline(deadline) != nil {
		return lost
	}
	if _, e = reader.ReadByte(); e != io.EOF {
		if errors.Is(e, os.ErrDeadlineExceeded) {
			return errors.New("CONTROL_BARRIER_EXIT_TIMEOUT")
		}
		return errors.New("CONTROL_BARRIER_UNEXPECTED_OUTPUT")
	}
	select {
	case <-done:
		if exitErr != nil {
			return errors.New("CONTROL_BARRIER_EXIT_FAILED")
		}
		if message == "WRITERS_RECOVERED" {
			captureErr.(*safeCaptureAbort).partialResumed = true
		}
		return nil
	case <-time.After(time.Until(deadline)):
		return errors.New("CONTROL_BARRIER_EXIT_TIMEOUT")
	}
}
