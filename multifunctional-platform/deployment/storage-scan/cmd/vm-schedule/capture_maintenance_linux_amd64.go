package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"os"
	"syscall"
)

const captureLockName = "maintenance.lock"

var (
	captureLockInvalid     = errors.New("STORAGE_CAPTURE_LOCK_FILE_INVALID")
	captureLockChanged     = errors.New("STORAGE_CAPTURE_LOCK_IDENTITY_CHANGED")
	captureArchiveInvalid  = errors.New("NEWS_CHECKPOINT_ARCHIVE_DIRECTORY_INVALID")
	captureEvidenceInvalid = errors.New("NEWS_CHECKPOINT_EVIDENCE_INVALID")
)

func captureArchiveStat(f *os.File, mid string, mode, gid uint32) (syscall.Stat_t, error) {
	var s syscall.Stat_t
	if mid == "" || observerMountID(f) != mid || syscall.Fstat(int(f.Fd()), &s) != nil || s.Uid != 0 || s.Gid != gid || s.Mode&(syscall.S_IFMT|07777) != mode || mode&syscall.S_IFMT == syscall.S_IFREG && s.Nlink != 1 {
		return s, captureLockChanged
	}
	return s, nil
}

func captureArchiveSame(f *os.File, mid string, s syscall.Stat_t) bool {
	got, e := captureArchiveStat(f, mid, s.Mode, s.Gid)
	return e == nil && s.Dev == got.Dev && s.Ino == got.Ino
}

func captureRawValid(raw []byte, cp string) bool {
	if len(raw) == 0 || len(raw) > 4<<20 {
		return false
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	var doc map[string]any
	if dec.Decode(&doc) != nil || doc["schema"] != "storage-checkpoint-capture-evidence-v2" || doc["state"] != "captured_unsigned" || doc["instance_id"] != "news-ru-production-vm113" || doc["checkpoint_id"] != cp || doc["profile"] != "news" || doc["fence_id"] != "fence-"+cp {
		return false
	}
	var b bytes.Buffer
	enc := json.NewEncoder(&b)
	enc.SetEscapeHTML(false)
	return enc.Encode(doc) == nil && bytes.Equal(raw, bytes.TrimSuffix(b.Bytes(), []byte("\n")))
}

// The caller must pin the archive UUID and plan, and return evidence only
// after the supervisor has confirmed that writers were restored.
func withCaptureArchive(cp string, fn func(check func() error) ([]byte, error)) error {
	return captureArchiveAt(archive, cp, fn)
}

func captureArchiveAt(root, cp string, fn func(func() error) ([]byte, error)) (err error) {
	if !cpName.MatchString(cp) || fn == nil {
		return captureArchiveInvalid
	}
	parent, e := switchDir(root, false)
	if e != nil {
		return captureArchiveInvalid
	}
	defer parent.Close()
	mid := observerMountID(parent)
	base, e := captureArchiveStat(parent, mid, syscall.S_IFDIR|0750, 10001)
	if e != nil {
		return captureArchiveInvalid
	}
	lock, e := observerOpen(parent, captureLockName, mid, syscall.O_RDWR|syscall.O_CREAT|syscall.O_NOCTTY)
	if e != nil {
		return captureLockInvalid
	}
	defer func() {
		if e := lock.Close(); err == nil {
			err = e
		}
	}()
	pinned, e := captureArchiveStat(lock, mid, syscall.S_IFREG|0600, 0)
	if e != nil {
		return captureLockInvalid
	}
	// Keep the persistent inode across runs. A conflicting holder is an
	// immediate refusal, never an invitation to replace or remove the lock.
	checkLock := func() error {
		now, e := switchDir(root, false)
		if e != nil {
			return captureLockChanged
		}
		defer now.Close()
		if !captureArchiveSame(now, mid, base) || !captureArchiveSame(parent, mid, base) || !captureArchiveSame(lock, mid, pinned) {
			return captureLockChanged
		}
		named, e := observerOpen(now, captureLockName, mid, 0x200000) // O_PATH
		if e != nil {
			return captureLockChanged
		}
		defer named.Close()
		if !captureArchiveSame(named, mid, pinned) {
			return captureLockChanged
		}
		return nil
	}
	if e = checkLock(); e != nil {
		return e
	}
	if e = syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); e != nil {
		if errors.Is(e, syscall.EWOULDBLOCK) {
			return errors.New("STORAGE_CAPTURE_LOCK_BUSY")
		}
		return captureLockInvalid
	}
	if e = checkLock(); e != nil {
		return e
	}

	// The directory itself reserves the attempt. Leave it and any partial
	// artifacts intact on every failure, including lost acknowledgements.
	if e = syscall.Mkdirat(int(parent.Fd()), cp, 0700); e != nil {
		if errors.Is(e, syscall.EEXIST) {
			return errors.New("NEWS_CHECKPOINT_ARCHIVE_ALREADY_EXISTS")
		}
		return e
	}
	if e = parent.Sync(); e != nil {
		return e
	}
	dst, e := observerOpen(parent, cp, mid, syscall.O_RDONLY|syscall.O_DIRECTORY)
	if e != nil {
		return captureArchiveInvalid
	}
	defer dst.Close()
	folder, e := captureArchiveStat(dst, mid, syscall.S_IFDIR|0700, 0)
	if e != nil {
		return captureArchiveInvalid
	}
	check := func() error {
		if e := checkLock(); e != nil {
			return e
		}
		named, e := observerOpen(parent, cp, mid, syscall.O_RDONLY|syscall.O_DIRECTORY)
		if e != nil {
			return captureArchiveInvalid
		}
		defer named.Close()
		if !captureArchiveSame(named, mid, folder) || !captureArchiveSame(dst, mid, folder) {
			return captureArchiveInvalid
		}
		return nil
	}
	if e = check(); e != nil {
		return e
	}
	raw, e := fn(check)
	if e != nil {
		return e
	}
	if e = check(); e != nil {
		return e
	}
	if !captureRawValid(raw, cp) {
		return captureEvidenceInvalid
	}
	if e = switchWrite(dst, "capture.json", raw, true); e != nil {
		return e
	}
	if e = dst.Sync(); e != nil {
		return e
	}
	read, e := journalRead(dst, "capture.json", true)
	if e != nil || !bytes.Equal(read, raw) {
		return captureEvidenceInvalid
	}
	return check()
}
