package main

import (
	"bytes"
	"context"
	"fmt"
	"news113/storage-scan/renewal"
	"os"
	"os/exec"
	"strings"
	"syscall"
	"time"
)

const link = "/opt/news113-storage-signer-staged/link/"
const uuid = "8292d473-723d-465f-bb9e-dcd0fb375917"
const volume = "/srv/dev-disk-by-uuid-" + uuid
const policy = "45dff11a10e30f85ab1dcf9665557b18d527972b4d2c30d63e8f2538fa51d8c5"

type limited []byte

func (l *limited) Write(p []byte) (int, error) {
	if len(*l)+len(p) >= 800000 {
		return 0, fmt.Errorf("response too large")
	}
	*l = append(*l, p...)
	return len(p), nil
}
func fetch(op string) ([]byte, error) {
	for i := 0; i < 3; i++ {
		if i > 0 {
			time.Sleep(time.Duration(3*i) * time.Second)
		}
		ctx, cancel := context.WithTimeout(context.Background(), 52*time.Second)
		cmd := exec.CommandContext(ctx, link+"vm113", op)
		cmd.WaitDelay = time.Second
		var result limited
		cmd.Stdout = &result
		err := cmd.Run()
		cancel()
		if err == nil {
			return result, nil
		}
	}
	return nil, fmt.Errorf("bridge unavailable")
}
func field(name string) string {
	out, err := exec.Command("/usr/bin/findmnt", "-no", name, "-M", volume).Output()
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(out))
}
func space(n int64) bool {
	var st syscall.Statfs_t
	if field("UUID") != uuid || syscall.Statfs(volume, &st) != nil || st.Frsize <= 0 {
		return false
	}
	return st.Bavail > uint64((n+(8<<30))/st.Frsize) && (st.Ffree > 1024 || st.Files == 0 && field("FSTYPE") == "btrfs")
}
func stage(payload []byte) ([]byte, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 52*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, link+"vm113", "stage-next")
	cmd.Stdin = bytes.NewReader(payload)
	cmd.WaitDelay = time.Second
	var result limited
	cmd.Stdout = &result
	err := cmd.Run()
	return result, err
}
func run() error {
	syscall.Umask(0077)
	if field("UUID") != uuid {
		return fmt.Errorf("mount unavailable")
	}
	fd, err := syscall.Open(link+"import.lock", syscall.O_WRONLY|syscall.O_CREAT|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0600)
	if err != nil {
		return err
	}
	defer syscall.Close(fd)
	if err = syscall.Flock(fd, syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		return err
	}
	var state string
	switch {
	case len(os.Args) == 1:
		state, err = renewal.Import(volume+"/news113-verified-import", policy, fetch, space)
	case len(os.Args) == 2 && os.Args[1] == "stage":
		state, err = renewal.StageNext(volume+"/news113-verified-import", policy, fetch, stage, time.Now().UTC())
	default:
		return fmt.Errorf("unknown operation")
	}
	if err == nil {
		fmt.Println(state)
	}
	return err
}
func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "NEWS_IMPORT_FAILED", err)
		os.Exit(1)
	}
}
