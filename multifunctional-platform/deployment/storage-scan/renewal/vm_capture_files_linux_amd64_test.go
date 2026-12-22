package renewal

import (
	"context"
	"os"
	"path/filepath"
	"testing"
)

func TestFileTargetSeparate(t *testing.T) {
	src := t.TempDir()
	if e := os.WriteFile(filepath.Join(src, "message"), []byte("test"), 0600); e != nil {
		t.Fatal(e)
	}
	ctx := context.Background()
	const cp = "news-vm113-123456abcdef"
	makeTarget := func(base string) string {
		dir := filepath.Join(base, cp)
		if e := os.Mkdir(dir, 0700); e != nil {
			t.Fatal(e)
		}
		return dir
	}
	same := makeTarget(t.TempDir())
	if _, e := CaptureFileTarget(ctx, "media", src, same); e == nil || e.Error() != "NEWS_CHECKPOINT_ARCHIVE_NOT_SEPARATE" {
		t.Fatal(e)
	}
	if _, e := CaptureFileTarget(ctx, "../media", src, same); e == nil {
		t.Fatal("scope")
	}
	if os.Getenv("NEWS_CAPTURE_CHECK_PYTHON") != "1" {
		t.Skip("requires separate tmpfs")
	}
	base, e := os.MkdirTemp("/dev/shm", "news-target-")
	if e != nil {
		t.Fatal(e)
	}
	defer os.RemoveAll(base)
	dest := makeTarget(base)
	for _, id := range []string{"media", "logs"} {
		d, e := CaptureFileTarget(ctx, id, src, dest)
		if e != nil {
			t.Fatal(e)
		}
		if number(d["source_entry_count"]) != 2 || d["component_id"] != id || d["artifact_kind"] != "file-volume-tar" {
			t.Fatal("facts")
		}
		if e = restoreVolume(ctx, filepath.Join(dest, d["artifact"].(string)), base, d["source_inventory_sha256"].(string), 2, 4096, nil); e != nil {
			t.Fatal(e)
		}
		if _, e = CaptureFileTarget(ctx, id, src, dest); e == nil {
			t.Fatal("overwritten")
		}
	}
}
