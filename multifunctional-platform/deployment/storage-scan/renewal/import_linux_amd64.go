package renewal

import (
	"bytes"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"syscall"
)

type Fetch func(string) ([]byte, error)

var checkpointName = regexp.MustCompile("^news-vm113-[a-f0-9]{12}$")
var required = []string{"backup", "restore", "capture", "policy", "capture_plan", "roster", "deployment", "source_runtime", "restored_runtime"}

// The bridge uses JSON with spaces. Reject duplicate keys before decoding.
func bridge(raw []byte) (document, error) {
	if len(raw) >= 800000 {
		return nil, badTransfer
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	var walk func(int) bool
	walk = func(depth int) bool {
		if depth > 8 {
			return false
		}
		t, e := dec.Token()
		if e != nil {
			return false
		}
		if t != json.Delim('{') {
			return t != json.Delim('[')
		}
		seen := map[string]bool{}
		for dec.More() {
			key, e := dec.Token()
			k, ok := key.(string)
			if e != nil || !ok || seen[k] || !walk(depth+1) {
				return false
			}
			seen[k] = true
		}
		t, e = dec.Token()
		return e == nil && t == json.Delim('}')
	}
	if !walk(0) {
		return nil, badTransfer
	}
	if _, err := dec.Token(); err != io.EOF {
		return nil, badTransfer
	}
	var d document
	dec = json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	if dec.Decode(&d) != nil || d == nil {
		return nil, badTransfer
	}
	return d, nil
}

func storeOnce(folder, name string, b []byte) error {
	path := filepath.Join(folder, name)
	if st, err := os.Lstat(path); err == nil {
		if !st.Mode().IsRegular() || st.Size() != int64(len(b)) || st.Sys().(*syscall.Stat_t).Nlink != 1 {
			return badTransfer
		}
		raw, e := os.ReadFile(path)
		if e != nil || !bytes.Equal(b, raw) {
			return badTransfer
		}
		return nil
	} else if !os.IsNotExist(err) {
		return err
	}
	dir, err := os.Open(folder)
	if err != nil {
		return err
	}
	defer dir.Close()
	f, err := os.CreateTemp(folder, ".incoming-*")
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	defer f.Close()
	if _, err = f.Write(b); err != nil {
		return err
	}
	if err = f.Sync(); err != nil {
		return err
	}
	return publishAt(int(dir.Fd()), filepath.Base(f.Name()), name)
}

func Import(root string, policyHash string, fetch Fetch, space func(int64) bool) (string, error) {
	get := func(op string) (document, error) {
		raw, err := fetch(op)
		if err != nil {
			return nil, err
		}
		return bridge(raw)
	}
	first, err := get("next-docs")
	if err != nil {
		return "", err
	}
	seq := number(first["sequence"])
	if seq < 12 {
		return "", badTransfer
	}
	if first["state"] == "waiting" {
		return fmt.Sprintf("WAITING %d", seq), nil
	}
	previous, _ := first["previous"].(string)
	docs, hashes := object(first["documents"]), object(first["sha256"])
	if first["state"] != "ready" || !shaPattern.MatchString(previous) || len(docs) != len(required) || len(hashes) != len(required) || hashes["policy"] != policyHash {
		return "", badTransfer
	}
	files := map[string][]byte{}
	for _, name := range required {
		text, _ := docs[name].(string)
		raw, e := base64.StdEncoding.Strict().DecodeString(text)
		if e != nil || len(raw) == 0 || digest(raw) != hashes[name] {
			return "", badTransfer
		}
		files[name] = raw
	}
	b := Bundle{Backup: files["backup"], Restore: files["restore"], Policy: files["policy"]}
	a, z := decode(b.Backup), decode(b.Restore)
	cp, _ := a["checkpoint_id"].(string)
	rows := list(a["components"])
	if !checkpointName.MatchString(cp) || a["instance_id"] != instance || z["checkpoint_id"] != cp || z["backup_receipt_sha256"] != hashes["backup"] || z["state"] != "passed" || z["isolated"] != true || z["paused"] != true || len(rows) != 14 {
		return "", badTransfer
	}
	size, e := components(list(object(decode(b.Policy)["mandate"])["components"]), rows, list(z["components"]))
	if e != nil {
		return "", e
	}
	seen := map[string]bool{}
	var items []artifact
	for _, row := range rows {
		d := object(row)
		name, _ := d["artifact"].(string)
		h, _ := d["sha256"].(string)
		item := artifact{name, h, number(d["byte_length"])}
		if !item.valid() || seen[name] || seen[item.partial()] {
			return "", badTransfer
		}
		seen[name] = true
		seen[item.partial()] = true
		items = append(items, item)
	}
	if !space(size) {
		return "", fmt.Errorf("RENEWAL_NO_SPACE")
	}
	volume, e := os.Open(filepath.Dir(root))
	if e != nil {
		return "", e
	}
	defer volume.Close()
	mid := mount(int(volume.Fd()))
	if mid == "" {
		return "", badTransfer
	}
	folder := filepath.Join(root, cp)
	ar := filepath.Join(folder, "archive")
	docdir := filepath.Join(folder, "documents")
	for _, path := range []string{root, folder, ar, docdir} {
		if err = os.Mkdir(path, 0700); err != nil && !os.IsExist(err) {
			return "", err
		}
		resolved, e := filepath.EvalSymlinks(path)
		if e != nil || resolved != path {
			return "", badTransfer
		}
		fd, e := syscall.Open(path, syscall.O_NOFOLLOW|syscall.O_DIRECTORY|syscall.O_RDONLY|syscall.O_CLOEXEC, 0)
		if e != nil {
			return "", e
		}
		var st syscall.Stat_t
		safe := syscall.Fstat(fd, &st) == nil && st.Mode&0077 == 0 && st.Uid == uint32(os.Geteuid()) && mount(fd) == mid
		syscall.Close(fd)
		if !safe {
			return "", badTransfer
		}
	}
	dir, e := os.Open(ar)
	if e != nil {
		return "", e
	}
	defer dir.Close()
	for i, item := range items {
		if err = collect(dir, item, func(off int64) (document, error) { return get(fmt.Sprintf("part:%d:%d:%d", seq, i, off)) }); err != nil {
			return "", err
		}
	}
	checkpoint, e := os.Open(folder)
	if e != nil {
		return "", e
	}
	defer checkpoint.Close()
	if _, e = CheckArchive(checkpoint, cp, b, [3]string{digest(b.Backup), digest(b.Restore), policyHash}); e != nil {
		return "", e
	}
	last, e := get("next-docs")
	if e != nil || !bytes.Equal(canonical(last), canonical(first)) {
		return "", fmt.Errorf("RENEWAL_GENERATION_CHANGED")
	}
	for _, name := range required {
		if err = storeOnce(docdir, name+".json", files[name]); err != nil {
			return "", err
		}
	}
	// Identical Python json.dumps spacing for this restricted ASCII receipt.
	payload := canonical(document{"checkpoint": cp, "sequence": seq, "previous": previous, "sha256": hashes})
	payload = []byte(strings.NewReplacer(",", ", ", ":", ": ").Replace(string(payload)))
	if err = storeOnce(folder, "transfer.json", payload); err != nil {
		return "", err
	}
	parent, e := os.Open(root)
	if e != nil {
		return "", e
	}
	defer parent.Close()
	if err = parent.Sync(); err != nil {
		return "", err
	}
	return fmt.Sprintf("TRANSFER_VERIFIED %s %d", cp, len(items)), nil
}
