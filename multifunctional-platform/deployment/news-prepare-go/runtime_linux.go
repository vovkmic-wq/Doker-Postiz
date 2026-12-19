package prepare

import (
	"context"
	"crypto/ed25519"
	"crypto/x509"
	"encoding/pem"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
)

func publicKey(path string) (ed25519.PublicKey, error) {
	real, e := filepath.EvalSymlinks(path)
	if e != nil || real != path || !filepath.IsAbs(path) {
		return nil, ErrAdmission
	}
	st, e := os.Stat(path)
	if e != nil || !st.Mode().IsRegular() || st.Size() > 4096 {
		return nil, ErrAdmission
	}
	b, e := os.ReadFile(path)
	block, rest := pem.Decode(b)
	if e != nil || block == nil || block.Type != "PUBLIC KEY" || len(rest) != 0 || len(block.Headers) != 0 || !strings.HasPrefix(string(b), "-----BEGIN PUBLIC KEY-----") {
		return nil, ErrAdmission
	}
	v, e := x509.ParsePKIXPublicKey(block.Bytes)
	k, ok := v.(ed25519.PublicKey)
	if e != nil || !ok {
		return nil, ErrAdmission
	}
	return k, nil
}

func matchMount(info, dir, device, root string) bool {
	if dir == "" || device == "" || root == "" {
		return false
	}
	count := 0
	for _, line := range strings.Split(info, "\n") {
		f := strings.Fields(line)
		if len(f) < 6 || f[4] != dir {
			continue
		}
		if f[2] != device || f[3] != root || !strings.Contains(","+f[5]+",", ",ro,") {
			return false
		}
		count++
	}
	return count == 1
}

// RuntimeAuthority loads the same read-only bindings as the Python worker.
// Trust inputs come from the deployment, never from the snapshot being checked.
func RuntimeAuthority() (Authority, error) {
	get := os.Getenv
	dir := get("EDITORIAL_STORAGE_ADMISSION_INPUT_DIR")
	info, e := os.ReadFile("/proc/self/mountinfo")
	if e != nil || get("EDITORIAL_STORAGE_ADMISSION_MODE") != "required" || !matchMount(string(info), dir, get("STORAGE_ADMISSION_DEVICE"), get("STORAGE_ADMISSION_MOUNT_ROOT")) {
		return Authority{}, ErrAdmission
	}
	inode, e := strconv.ParseUint(get("STORAGE_ADMISSION_DIRECTORY_INODE"), 10, 64)
	var st syscall.Stat_t
	if e != nil || inode == 0 || syscall.Lstat(dir, &st) != nil || st.Ino != inode || st.Mode&syscall.S_IFMT != syscall.S_IFDIR {
		return Authority{}, ErrAdmission
	}
	a := Authority{Directory: dir, Device: st.Dev, Inode: inode, PolicyHash: get("EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256"), PolicyID: get("EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID"), SnapshotID: get("EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID")}
	if !hash.MatchString(a.PolicyHash) || a.PolicyID == "" || a.SnapshotID == "" {
		return Authority{}, ErrAdmission
	}
	a.PolicyKey, e = publicKey(get("EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE"))
	if e != nil {
		return Authority{}, e
	}
	a.SnapshotKey, e = publicKey(get("EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE"))
	if e != nil {
		return Authority{}, e
	}
	return a, nil
}

// ActiveReady selects a generation only. WithReceipt must validate it again
// under the shared lock before any operation.
func (a Authority) ActiveReady(ctx context.Context) (string, error) {
	if ctx.Err() != nil {
		return "", ctx.Err()
	}
	fd, e := syscall.Open(a.Directory, syscall.O_DIRECTORY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if e != nil {
		return "", ErrAdmission
	}
	defer syscall.Close(fd)
	var st syscall.Stat_t
	if syscall.Fstat(fd, &st) != nil || st.Dev != a.Device || st.Ino != a.Inode {
		return "", ErrAdmission
	}
	data, e := readAt(fd, "snapshot.ready.json")
	if e != nil {
		return "", ErrAdmission
	}
	return sha(data), nil
}
