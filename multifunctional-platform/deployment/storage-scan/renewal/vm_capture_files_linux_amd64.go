package renewal

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"syscall"
)

// File targets are resolved from the approved plan, never from a filename
// supplied in an archive. Require a separate filesystem for the backup.
func CaptureFileTarget(ctx context.Context, id, source, archive string) (document, error) {
	switch id {
	case "hourly-articles", "logs", "media", "state", "uploads", "elastic-repo":
	default:
		return nil, captureVolumeInvalid
	}
	cp := filepath.Base(archive)
	if !checkpointName.MatchString(cp) {
		return nil, captureVolumeInvalid
	}
	src, e := restoreDirectory(source)
	if e != nil {
		return nil, e
	}
	defer src.Close()
	dst, e := restoreDirectory(archive)
	if e != nil {
		return nil, e
	}
	defer dst.Close()
	var first, last syscall.Stat_t
	if syscall.Fstat(int(src.Fd()), &first) != nil || syscall.Fstat(int(dst.Fd()), &last) != nil || last.Mode&0777 != 0700 || last.Uid != uint32(os.Geteuid()) {
		return nil, captureVolumeInvalid
	}
	if first.Dev == last.Dev {
		return nil, errors.New("NEWS_CHECKPOINT_ARCHIVE_NOT_SEPARATE")
	}
	name := cp + "." + id + ".tar"
	out := filepath.Join(archive, name)
	if _, e := os.Lstat(out); !os.IsNotExist(e) {
		return nil, errors.New("NEWS_CHECKPOINT_ARCHIVE_ALREADY_EXISTS")
	}
	facts, e := captureVolume(ctx, source, out, id == "media")
	if e != nil {
		return nil, e
	}
	for _, pair := range []struct {
		path string
		st   syscall.Stat_t
	}{{source, first}, {archive, last}} {
		f, e := restoreDirectory(pair.path)
		if e != nil {
			return nil, captureVolumeChanged
		}
		var s syscall.Stat_t
		e = syscall.Fstat(int(f.Fd()), &s)
		f.Close()
		if e != nil || s.Dev != pair.st.Dev || s.Ino != pair.st.Ino || s.Mode != pair.st.Mode || s.Uid != pair.st.Uid || s.Gid != pair.st.Gid {
			return nil, captureVolumeChanged
		}
	}
	pin, _ := facts["artifact_sha256"].(string)
	n, _ := facts["byte_length"].(int64)
	if _, e := restoreRead(ctx, int(dst.Fd()), mount(int(dst.Fd())), name, pin, n); e != nil {
		return nil, e
	}
	facts["component_id"] = id
	facts["artifact"] = name
	facts["artifact_kind"] = "file-volume-tar"
	return decode(canonical(facts)), nil
}
