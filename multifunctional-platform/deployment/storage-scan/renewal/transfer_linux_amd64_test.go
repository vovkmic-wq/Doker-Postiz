package renewal

import (
	"bytes"
	"compress/zlib"
	"encoding/base64"
	"errors"
	"os"
	"path/filepath"
	"testing"
)

func packet(hash string, pos int64, raw []byte) document {
	var b bytes.Buffer
	w := zlib.NewWriter(&b)
	w.Write(raw)
	w.Close()
	return decode(canonical(document{"sha256": hash, "offset": pos, "length": len(raw), "data": base64.StdEncoding.EncodeToString(b.Bytes())}))
}
func TestResume(t *testing.T) {
	path := t.TempDir()
	if err := os.Chmod(path, 0700); err != nil {
		t.Fatal(err)
	}
	dir, err := os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	raw := []byte("original")
	a := artifact{"news.media.tar", digest(raw), 8}
	interrupted := errors.New("disconnect")
	err = collect(dir, a, func(pos int64) (document, error) {
		if pos == 0 {
			return packet(a.Hash, 0, raw[:3]), nil
		}
		if pos != 3 {
			t.Fatal(pos)
		}
		return nil, interrupted
	})
	if err != interrupted {
		t.Fatal(err)
	}
	dir.Close()
	if _, err = os.Stat(filepath.Join(path, a.Name)); !os.IsNotExist(err) {
		t.Fatal("published incomplete file")
	}
	dir, err = os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer dir.Close()
	err = collect(dir, a, func(pos int64) (document, error) {
		if pos != 3 {
			t.Fatal(pos)
		}
		return packet(a.Hash, pos, raw[3:]), nil
	})
	if err != nil {
		t.Fatal(err)
	}
	if err = collect(dir, a, nil); err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(path, a.Name), []byte("corrupt!"), 0600); err != nil {
		t.Fatal(err)
	}
	if collect(dir, a, nil) == nil {
		t.Fatal("corrupt final file")
	}
}
func TestPacketGuard(t *testing.T) {
	a := artifact{"db.dump", digest([]byte("abcd")), 4}
	for _, k := range []string{"offset", "length", "sha256", "data", "trailing", "excess"} {
		r := packet(a.Hash, 0, []byte("abcd"))
		switch k {
		case "trailing":
			b, _ := base64.StdEncoding.DecodeString(r["data"].(string))
			r["data"] = base64.StdEncoding.EncodeToString(append(b, 0))
		case "excess":
			r = packet(a.Hash, 0, []byte("abcde"))
		default:
			r[k] = nil
		}
		if _, err := unpack(r, a, 0); err == nil {
			t.Fatal(k)
		}
	}
}
