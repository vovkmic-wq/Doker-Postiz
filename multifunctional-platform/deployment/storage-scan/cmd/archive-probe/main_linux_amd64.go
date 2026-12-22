// Verify an existing OMV checkpoint against three independently supplied pins.
package main

import (
	"fmt"
	"io"
	"news113/storage-scan/renewal"
	"os"
	"path/filepath"
	"syscall"
)

func run() error {
	if len(os.Args) != 5 {
		return fmt.Errorf("usage: archive-probe path backup_sha restore_sha policy_sha")
	}
	path := os.Args[1]
	abs, err := filepath.EvalSymlinks(path)
	if err != nil || !filepath.IsAbs(path) || abs != path {
		return fmt.Errorf("invalid root")
	}
	root, err := os.Open(path)
	if err != nil {
		return err
	}
	defer root.Close()
	fd, err := syscall.Openat(int(root.Fd()), "documents", syscall.O_RDONLY|syscall.O_DIRECTORY|syscall.O_CLOEXEC|syscall.O_NOFOLLOW, 0)
	if err != nil {
		return err
	}
	defer syscall.Close(fd)
	var bundle renewal.Bundle
	for name, target := range map[string]*[]byte{"backup.json": &bundle.Backup, "restore.json": &bundle.Restore, "policy.json": &bundle.Policy} {
		n, e := syscall.Openat(fd, name, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_NONBLOCK, 0)
		if e != nil {
			return e
		}
		f := os.NewFile(uintptr(n), name)
		defer f.Close()
		info, e := f.Stat()
		if e != nil || !info.Mode().IsRegular() || info.Size() > 1048576 {
			return fmt.Errorf("invalid receipt")
		}
		*target, e = io.ReadAll(io.LimitReader(f, 1048576))
		if e != nil {
			return e
		}
	}
	report, err := renewal.CheckArchive(root, filepath.Base(path), bundle, [3]string{os.Args[2], os.Args[3], os.Args[4]})
	if err == nil {
		fmt.Printf("verified_files=%d bytes=%d\n", report.Count, report.Bytes)
	}
	return err
}
func main() {
	if run() != nil {
		fmt.Fprintln(os.Stderr, "ARCHIVE_CHECK_FAILED")
		os.Exit(1)
	}
}
