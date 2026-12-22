package main

import (
	"crypto/sha256"
	"fmt"
	"io"
	"os"
	"strings"
	"syscall"
)

// Fixed ASCII keys in Python sort_keys order.
var checkpointScopeNames = [...]string{
	"baseline.json", "capture-guest.local.py", "check_e3_search_restore.py",
	"checkpoint_docker_binding.py", "checkpoint_postgres_artifact.py", "inspect.py",
	"news_checkpoint_restore.py", "switch16.py", "volume_checkpoint.py",
}

func checkpointFileDigest(d *os.File, name string) (string, error) {
	fd, e := syscall.Openat(int(d.Fd()), name, switchFlags|syscall.O_RDONLY, 0)
	if e != nil {
		return "", e
	}
	f := os.NewFile(uintptr(fd), name)
	defer f.Close()
	var a, z syscall.Stat_t
	if syscall.Fstat(fd, &a) != nil || a.Mode&syscall.S_IFMT != syscall.S_IFREG || a.Uid != 0 || a.Nlink != 1 || a.Mode&0022 != 0 {
		return "", badRead
	}
	h := sha256.New()
	if _, e = io.CopyN(h, f, a.Size); e != nil {
		return "", e
	}
	if syscall.Fstat(fd, &z) != nil || z.Size != a.Size || z.Ctim != a.Ctim || z.Mtim != a.Mtim {
		return "", badRead
	}
	return fmt.Sprintf("%x", h.Sum(nil)), nil
}

func checkpointScope(dir, expected string) error {
	d, e := switchDir(dir, true)
	if e != nil {
		return e
	}
	defer d.Close()
	var before, after syscall.Stat_t
	if syscall.Fstat(int(d.Fd()), &before) != nil {
		return badRead
	}
	var fields []string
	for _, name := range checkpointScopeNames {
		digest, e := checkpointFileDigest(d, name)
		if e != nil {
			return e
		}
		// Default Python json.dumps separators include one space.
		fields = append(fields, fmt.Sprintf("%q: %q", name, digest))
	}
	if sum([]byte("{"+strings.Join(fields, ", ")+"}")) != expected {
		return badRead
	}
	current, e := switchDir(dir, true)
	if e != nil {
		return e
	}
	defer current.Close()
	if syscall.Fstat(int(current.Fd()), &after) != nil || before.Dev != after.Dev || before.Ino != after.Ino || before.Ctim != after.Ctim {
		return badRead
	}
	return nil
}
