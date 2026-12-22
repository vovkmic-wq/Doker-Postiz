package main

import (
	"bufio"
	"errors"
	"io"
	"os"
	"os/exec"
	"time"
)

// runFencedCapture reserves fd 3 and 4 for the handshake. The caller owns
// the overall process timeout. Never kill a child while it restores writers.
func runFencedCapture(cmd *exec.Cmd, stopped func() error) error {
	start := errors.New("CAPTURE_PIPE_START_FAILED")
	protocol := errors.New("CAPTURE_PIPE_PROTOCOL")
	if cmd == nil || cmd.Process != nil || stopped == nil || len(cmd.ExtraFiles) != 0 {
		return start
	}
	request, childRequest, err := os.Pipe()
	if err != nil {
		return start
	}
	defer request.Close()
	defer childRequest.Close()
	childReply, reply, err := os.Pipe()
	if err != nil {
		return start
	}
	defer childReply.Close()
	defer reply.Close()
	cmd.ExtraFiles = []*os.File{childRequest, childReply}
	err = cmd.Start()
	cmd.ExtraFiles = nil
	if err != nil {
		return start
	}
	childRequest.Close()
	childReply.Close()
	done := make(chan struct{})
	var exitErr error
	go func() {
		exitErr = cmd.Wait()
		// A grandchild inheriting fd 3 cannot hold the parent open after exit.
		_ = request.SetReadDeadline(time.Now().Add(time.Second))
		close(done)
	}()
	defer func() {
		reply.Close()
		request.Close()
		<-done
	}()
	reader := bufio.NewReaderSize(request, 64)
	line, err := reader.ReadSlice('\n')
	if err != nil || string(line) != "WRITERS_STOPPED\n" || reader.Buffered() != 0 {
		return protocol
	}
	select {
	case <-done:
		return protocol
	default:
	}
	deadline := time.Now().Add(8 * time.Second)
	if err = stopped(); err != nil {
		return err
	}
	if !time.Now().Before(deadline) || reply.SetWriteDeadline(deadline) != nil {
		return protocol
	}
	if _, err = io.WriteString(reply, "RELEASED\n"); err != nil {
		return protocol
	}
	reply.Close()
	if _, err = reader.ReadByte(); err != io.EOF {
		return protocol
	}
	<-done
	if exitErr != nil {
		return errors.New("CAPTURE_PIPE_EXIT_FAILED")
	}
	return nil
}
