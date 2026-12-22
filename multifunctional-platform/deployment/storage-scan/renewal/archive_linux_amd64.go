package renewal

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"os"
	"regexp"
	"strings"
	"syscall"
)

type ArchiveReport struct {
	Count int
	Bytes int64
}

var badArchive = errors.New("RENEWAL_ARCHIVE_INVALID")
var artifactID = regexp.MustCompile("^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")

func mount(fd int) string {
	raw, err := os.ReadFile(fmt.Sprintf("/proc/self/fdinfo/%d", fd))
	if err == nil {
		for _, line := range strings.Split(string(raw), "\n") {
			if strings.HasPrefix(line, "mnt_id:") {
				return strings.TrimSpace(line[7:])
			}
		}
	}
	return ""
}

func checkFile(dir int, dev uint64, id, name, expected string, size int64) error {
	if name == "" || name == "." || name == ".." || strings.ContainsAny(name, "/\\\x00") || size <= 0 {
		return badArchive
	}
	fd, err := syscall.Openat(dir, name, syscall.O_RDONLY|syscall.O_CLOEXEC|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if err != nil {
		return badArchive
	}
	f := os.NewFile(uintptr(fd), name)
	defer f.Close()
	var before, after syscall.Stat_t
	if syscall.Fstat(fd, &before) != nil || before.Mode&syscall.S_IFMT != syscall.S_IFREG || before.Dev != dev || before.Nlink != 1 || before.Size != size || mount(fd) != id {
		return badArchive
	}
	h := sha256.New()
	if n, e := io.CopyN(h, f, size); e != nil || n != size || hex.EncodeToString(h.Sum(nil)) != expected {
		return badArchive
	}
	if syscall.Fstat(fd, &after) != nil || before.Ctim != after.Ctim || before.Mtim != after.Mtim || after.Size != size || after.Nlink != 1 {
		return badArchive
	}
	return nil
}

// CheckArchive takes the checkpoint directory already opened on the trusted
// volume. The receipt digests must come from the independent generation.
func CheckArchive(root *os.File, checkpoint string, b Bundle, pins [3]string) (ArchiveReport, error) {
	return checkArchiveAt(root, "archive", checkpoint, b, pins)
}

// The isolated signer sees only the read-only archive bind mount, never
// the checkpoint parent. Anchor the traversal on the mount's own descriptor.
func checkArchiveAt(root *os.File, child, checkpoint string, b Bundle, pins [3]string) (ArchiveReport, error) {
	fail := func() (ArchiveReport, error) { return ArchiveReport{}, badArchive }
	if root == nil {
		return fail()
	}
	if child == "." {
		var fs syscall.Statfs_t
		if syscall.Fstatfs(int(root.Fd()), &fs) != nil || fs.Flags&1 == 0 {
			return fail()
		}
	} else if child != "archive" {
		return fail()
	}
	if digest(b.Backup) != pins[0] || digest(b.Restore) != pins[1] || digest(b.Policy) != pins[2] {
		return fail()
	}
	a, z, y := decode(b.Backup), decode(b.Restore), decode(b.Policy)
	at, _ := a["verified_at"].(string)
	zt, _ := z["verified_at"].(string)
	if len(b.Backup) > 1<<20 || len(b.Restore) > 1<<20 || len(a) != 7 || len(z) != 10 || !strings.HasSuffix(at, "Z") || !strings.HasSuffix(zt, "Z") || stamp(at).IsZero() || stamp(zt).Before(stamp(at)) {
		return fail()
	}
	for _, item := range list(z["components"]) {
		if len(object(item)) != 2 {
			return fail()
		}
	}
	if checkpoint == "" || a["checkpoint_id"] != checkpoint || z["checkpoint_id"] != checkpoint || z["backup_receipt_sha256"] != pins[0] ||
		a["state"] != "verified" || z["state"] != "passed" || z["isolated"] != true || z["paused"] != true ||
		a["schema"] != "storage-backup-receipt-v1" || z["schema"] != "storage-restore-receipt-v1" || y["schema"] != "storage-policy-v4" {
		return fail()
	}
	for _, d := range []document{a, z, y} {
		if d["instance_id"] != instance || d["profile"] != "news" {
			return fail()
		}
	}
	rows := list(a["components"])
	size, err := components(list(object(y["mandate"])["components"]), rows, list(z["components"]))
	if err != nil {
		return fail()
	}
	fd, err := syscall.Openat(int(root.Fd()), child, syscall.O_DIRECTORY|syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		return fail()
	}
	dir := os.NewFile(uintptr(fd), "archive")
	defer dir.Close()
	var before, after syscall.Stat_t
	id := mount(fd)
	if id == "" || id != mount(int(root.Fd())) || syscall.Fstat(fd, &before) != nil {
		return fail()
	}
	names, err := dir.Readdirnames(len(rows) + 1)
	if err != nil || len(names) != len(rows) {
		return fail()
	}
	pending := map[string]bool{}
	for _, name := range names {
		pending[name] = true
	}
	for _, item := range rows {
		row := object(item)
		name, _ := row["artifact"].(string)
		expected, _ := row["sha256"].(string)
		fingerprint, _ := row["source_fingerprint_sha256"].(string)
		if len(row) != 5 || !artifactID.MatchString(name) || !validPin.MatchString(fingerprint) || !validPin.MatchString(expected) || !pending[name] || checkFile(fd, before.Dev, id, name, expected, number(row["byte_length"])) != nil {
			return fail()
		}
		delete(pending, name)
	}
	if syscall.Fstat(fd, &after) != nil || after.Ctim != before.Ctim || after.Mtim != before.Mtim {
		return fail()
	}
	return ArchiveReport{len(rows), size}, nil
}
