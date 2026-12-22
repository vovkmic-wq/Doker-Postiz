package renewal

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"context"
	"crypto/sha256"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
)

func TestVolumeSeparators(t *testing.T) {
	name := "x\u2028\u2029" + `\u2028`
	if string(volumeJSON(document{"path": name})) != `{"path":"x`+"\u2028\u2029"+`\\u2028"}` {
		t.Fatal("separator encoding")
	}
}
func TestVolumeReject(t *testing.T) {
	for _, bad := range []string{"../bad", "/tmp/bad", ".", "symlink", "hardlink", "missing/x", "duplicate", "oversize", "badmode", "badcrc", ""} {
		t.Run(bad, func(t *testing.T) {
			var raw bytes.Buffer
			zip := gzip.NewWriter(&raw)
			a := tar.NewWriter(zip)
			put := func(name string, kind byte) {
				h := &tar.Header{Name: name, Mode: 0700, Typeflag: kind, Uid: os.Getuid(), Gid: os.Getgid()}
				if kind == tar.TypeReg {
					h.Size = 1
				}
				if name == "badmode" {
					h.Mode = 04755
				}
				if kind == tar.TypeSymlink || kind == tar.TypeLink {
					h.Linkname = "/etc"
				}
				if e := a.WriteHeader(h); e != nil {
					t.Fatal(e)
				}
				if kind == tar.TypeReg {
					if _, e := a.Write([]byte("X")); e != nil {
						t.Fatal(e)
					}
				}
			}
			put("./", tar.TypeDir)
			put("duplicate", tar.TypeReg)
			switch bad {
			case "symlink":
				put(bad, tar.TypeSymlink)
			case "hardlink":
				put(bad, tar.TypeLink)
			case "", "badcrc":
				put("файл", tar.TypeReg)
			default:
				put(bad, tar.TypeReg)
			}
			if a.Close() != nil || zip.Close() != nil {
				t.Fatal("write")
			}
			if bad == "badcrc" {
				raw.Bytes()[raw.Len()-1] ^= 1
			}
			limit := int64(2)
			if bad == "oversize" {
				limit = 1
			}
			target := t.TempDir() + "/volume"
			e := unpackVolume(context.Background(), &raw, target, 3, limit)
			if (e == nil) != (bad == "") {
				t.Fatal(bad, e)
			}
		})
	}
}
func TestVolumePython(t *testing.T) {
	dir := os.Getenv("NEWS_VOLUME_FIXTURE")
	if dir == "" {
		t.Skip("requires external volume fixture")
	}
	ctx := context.Background()
	spec, e := os.ReadFile(filepath.Join(dir, "fixture"))
	if e != nil {
		t.Fatal("fixture")
	}
	rows := strings.Split(strings.TrimSpace(string(spec)), "\n")
	if len(rows) < 1 || len(rows) > 6 {
		t.Fatal("count")
	}
	for _, line := range rows {
		fields := strings.Split(line, " ")
		if len(fields) != 4 || !filepath.IsAbs(fields[0]) || !shaPattern.MatchString(fields[1]) {
			t.Fatal("fixture fields")
		}
		n, e := strconv.Atoi(fields[3])
		if e != nil || n < 1 || n > 100000 {
			t.Fatal("count")
		}
		hash := func() {
			f, e := os.Open(fields[0])
			if e != nil {
				t.Fatal("open")
			}
			defer f.Close()
			h := sha256.New()
			if _, e = io.Copy(h, f); e != nil || fmt.Sprintf("%x", h.Sum(nil)) != fields[1] {
				t.Fatal("archive hash")
			}
		}
		if os.Getenv("NEWS_VOLUME_RESOURCE_CHECK") == "1" {
			if e := ReadyForRestore(ctx, os.ReadFile); e != nil {
				t.Fatal(e)
			}
		}
		hash()
		if e := restoreVolume(ctx, fields[0], dir, fields[2], n, 1<<30, nil); e != nil {
			t.Fatal(n, e)
		}
		hash()
		t.Log("verified entries", n)
	}
}
