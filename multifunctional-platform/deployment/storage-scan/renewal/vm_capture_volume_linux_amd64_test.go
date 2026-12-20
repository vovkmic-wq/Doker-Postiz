package renewal

import (
	"context"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
)

func TestCaptureVolumeRoundtrip(t *testing.T) {
	for _, compress := range []bool{false, true} {
		name := "plain"
		if compress {
			name = "gzip"
		}
		t.Run(name, func(t *testing.T) {
			base := t.TempDir()
			source := filepath.Join(base, "source")
			for _, sub := range []string{"z", "б/д", "empty"} {
				if e := os.MkdirAll(filepath.Join(source, sub), 0750); e != nil {
					t.Fatal(e)
				}
			}
			for _, part := range []string{"a", "z/b", "б/д/файл", "sep\u2028\u2029", "empty/" + strings.Repeat("x", 130)} {
				if e := os.WriteFile(filepath.Join(source, part), []byte(part), 0640); e != nil {
					t.Fatal(e)
				}
			}
			ctx := context.Background()
			hash, n, e := volumeInventory(ctx, source)
			if e != nil {
				t.Fatal(e)
			}
			output := filepath.Join(base, "archive")
			d, e := captureVolume(ctx, source, output, compress)
			if e != nil {
				t.Fatal(e)
			}
			data, e := os.ReadFile(output)
			if e != nil || d["byte_length"] != int64(len(data)) || d["artifact_sha256"] != digest(data) || d["source_inventory_sha256"] != hash || d["source_entry_count"] != n {
				t.Fatal("mismatch", d, hash, n, e)
			}
			target := filepath.Join(base, "restored")
			f, e := os.Open(output)
			if e != nil {
				t.Fatal(e)
			}
			defer f.Close()
			if e = unpackVolume(ctx, f, target, n, 4096); e != nil {
				t.Fatal(e)
			}
			got, count, e := volumeInventory(ctx, target)
			if e != nil || got != hash || n != count {
				t.Fatal("readback", got, count, e)
			}
			if _, e = captureVolume(ctx, source, output, !compress); e == nil {
				t.Fatal("overwrite")
			}
			if existing, e := os.ReadFile(output); e != nil || digest(existing) != digest(data) {
				t.Fatal("archive changed")
			}
			if os.Getenv("NEWS_CAPTURE_CHECK_PYTHON") == "1" {
				cmd := exec.Command("python3", "-B", "-c", `import sys,json,hashlib
from pathlib import Path
sys.path.insert(0,"../../e8")
from volume_checkpoint import inventory,restore_archive
src,archive,dst=map(Path,sys.argv[1:4])
dst.mkdir()
restore_archive(archive,dst)
assert inventory(dst)==inventory(src)
assert hashlib.sha256(json.dumps(inventory(src),ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()==sys.argv[4]`, source, output, filepath.Join(base, "from-python"), hash)
				if out, e := cmd.CombinedOutput(); e != nil {
					t.Fatalf("python: %v %s", e, out)
				}
			}
		})
	}
}

func TestCaptureVolumeUnsafe(t *testing.T) {
	for _, mode := range []string{"symlink", "hardlink", "fifo", "special", "inside", "cancel", "mutation", "newfile"} {
		t.Run(mode, func(t *testing.T) {
			base := t.TempDir()
			src := filepath.Join(base, "src")
			if e := os.Mkdir(src, 0700); e != nil {
				t.Fatal(e)
			}
			file := filepath.Join(src, "file")
			if e := os.WriteFile(file, []byte("original"), 0600); e != nil {
				t.Fatal(e)
			}
			extra := filepath.Join(src, "extra")
			out := filepath.Join(base, "out")
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			var e error
			switch mode {
			case "symlink":
				e = os.Symlink(file, extra)
			case "hardlink":
				e = os.Link(file, extra)
			case "fifo":
				e = syscall.Mkfifo(extra, 0600)
			case "special":
				e = syscall.Chmod(file, 04600)
			case "inside":
				out = extra
			case "cancel":
				cancel()
			case "mutation", "newfile":
				f, e := os.Open(src)
				if e != nil {
					t.Fatal(e)
				}
				defer f.Close()
				fd := int(f.Fd())
				rows, e := captureVolumeList(ctx, fd)
				if e != nil {
					t.Fatal(e)
				}
				expected, e := writeVolumeTree(ctx, fd, rows, io.Discard)
				if e != nil {
					t.Fatal(e)
				}
				if mode == "newfile" {
					file = extra
				}
				if e = os.WriteFile(file, []byte("modified"), 0600); e != nil {
					t.Fatal(e)
				}
				if e = verifyVolumeTree(ctx, fd, src, rows, expected); e == nil {
					t.Fatal("mutation ignored")
				}
				return
			}
			if e != nil {
				t.Fatal(e)
			}
			if _, e = captureVolume(ctx, src, out, true); e == nil {
				t.Fatal("invalid source accepted")
			}
			if _, e = os.Stat(out); !os.IsNotExist(e) {
				t.Fatal("partial output")
			}
		})
	}
}
