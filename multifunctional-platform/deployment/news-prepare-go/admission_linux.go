package prepare

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unicode/utf8"
)

// Authority must be configured from separately pinned public keys.
type Authority struct {
	Directory, PolicyHash, PolicyID, SnapshotID string
	PolicyKey, SnapshotKey                      ed25519.PublicKey
	Device, Inode                               uint64
}

func signed(data []byte, keyID string, pub ed25519.PublicKey) bool {
	if len(pub) != ed25519.PublicKeySize || keyID == "" {
		return false
	}
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.UseNumber()
	var doc map[string]any
	if dec.Decode(&doc) != nil {
		return false
	}
	sig, ok := doc["signature"].(map[string]any)
	if !ok || len(sig) != 3 || sig["algorithm"] != "Ed25519" || sig["key_id"] != keyID {
		return false
	}
	val, ok := sig["value"].(string)
	if !ok {
		return false
	}
	signature, err := base64.StdEncoding.Strict().DecodeString(val)
	if err != nil {
		return false
	}
	delete(doc, "signature")
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetEscapeHTML(false)
	if enc.Encode(doc) != nil {
		return false
	}
	return ed25519.Verify(pub, bytes.TrimSuffix(buf.Bytes(), []byte("\n")), signature)
}
func retentionNull(p []string) bool {
	if len(p) == 5 && p[0] == ".mandate" && p[1] == ".rules" {
		p = p[2:]
	}
	return len(p) == 3 && p[0] == ".data_classes" && p[1] == "" && (p[2] == ".archive_after_days" || p[2] == ".archive_retention_days" || p[2] == ".hot_retention_days")
}

func policyDocument(b []byte) obj {
	d := json.NewDecoder(bytes.NewReader(b))
	d.UseNumber()
	if !utf8.Valid(b) || !walkJSON(d, 0, []string{}) {
		return nil
	}
	if _, e := d.Token(); e != io.EOF {
		return nil
	}
	d = json.NewDecoder(bytes.NewReader(b))
	d.UseNumber()
	var v obj
	if d.Decode(&v) != nil {
		return nil
	}
	return v
}

func readAt(dir int, name string) ([]byte, error) {
	fd, e := syscall.Openat(dir, name, syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_NONBLOCK|syscall.O_RDONLY, 0)
	if e != nil {
		return nil, e
	}
	f := os.NewFile(uintptr(fd), name)
	defer f.Close()
	st, e := f.Stat()
	if e != nil || !st.Mode().IsRegular() || st.Size() > 4<<20 {
		return nil, ErrAdmission
	}
	b, e := io.ReadAll(io.LimitReader(f, 4<<20+1))
	if e != nil || int64(len(b)) != st.Size() || (name == "policy.json" && policyDocument(b) == nil) || (name != "policy.json" && !uniqueJSON(b)) {
		return nil, ErrAdmission
	}
	return b, nil
}
func (a Authority) WithReceipt(ctx context.Context, t Task, commit func(json.RawMessage) error) error {
	if !filepath.IsAbs(a.Directory) || filepath.Clean(a.Directory) != a.Directory || strings.Contains(a.Directory, "..") {
		return ErrAdmission
	}
	canonical, e := filepath.EvalSymlinks(a.Directory)
	if e != nil || canonical != a.Directory {
		return ErrAdmission
	}
	dir, e := syscall.Open(a.Directory, syscall.O_DIRECTORY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if e != nil {
		return ErrAdmission
	}
	defer syscall.Close(dir)
	var st syscall.Stat_t
	if syscall.Fstat(dir, &st) != nil || st.Dev != a.Device || st.Ino != a.Inode {
		return ErrAdmission
	}
	var fs syscall.Statfs_t
	if syscall.Fstatfs(dir, &fs) != nil || fs.Flags&1 == 0 {
		return ErrAdmission
	}
	lock, e := syscall.Openat(dir, ".snapshot.lock", syscall.O_RDONLY|syscall.O_NONBLOCK|syscall.O_CLOEXEC|syscall.O_NOFOLLOW, 0)
	if e != nil {
		return ErrAdmission
	}
	defer syscall.Close(lock)
	if syscall.Fstat(lock, &st) != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Nlink != 1 || syscall.Flock(lock, syscall.LOCK_SH|syscall.LOCK_NB) != nil {
		return ErrAdmission
	}
	policy, e := readAt(dir, "policy.json")
	if e != nil || sha(policy) != a.PolicyHash || !signed(policy, a.PolicyID, a.PolicyKey) {
		return ErrAdmission
	}
	snap, e := readAt(dir, "snapshot.json")
	if e != nil || !signed(snap, a.SnapshotID, a.SnapshotKey) {
		return ErrAdmission
	}
	ready, e := readAt(dir, "snapshot.ready.json")
	var m map[string]string
	if e != nil || sha(ready) != t.Admission || json.Unmarshal(ready, &m) != nil || len(m) != 2 || m["schema"] != "storage-snapshot-ready-v1" || m["snapshot_sha256"] != sha(snap) {
		return ErrAdmission
	}
	receipt, e := evaluateV4(ctx, t, policy, snap)
	if e != nil {
		return ErrAdmission
	}
	var data map[string]any
	if !uniqueJSON(receipt) || json.Unmarshal(receipt, &data) != nil || data["policy_sha256"] != a.PolicyHash || data["snapshot_sha256"] != sha(snap) || data["ready_sha256"] != t.Admission || data["allowed"] != true || data["operation"] != "new_preparation" || data["profile"] != "news" || data["instance_id"] != t.Instance {
		return ErrAdmission
	}
	var p struct {
		Max int `json:"metric_max_age_seconds"`
	}
	var s struct {
		At time.Time `json:"observed_at"`
	}
	if json.Unmarshal(policy, &p) != nil || json.Unmarshal(snap, &s) != nil || p.Max <= 0 || p.Max > 86400 {
		return ErrAdmission
	}
	age := time.Since(s.At)
	if age < 0 || age >= time.Duration(p.Max)*time.Second {
		return ErrAdmission
	}
	return commit(receipt)
}
