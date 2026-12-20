package renewal

import (
	"bytes"
	"crypto/x509"
	"encoding/base64"
	"encoding/pem"
	"os"
	"path/filepath"
	"syscall"
)

// NextCheckpoint validates the VM bridge envelope before using any part of
// it as a path. Empty means the authenticated peer reported waiting.
func NextCheckpoint(raw []byte, policy string) (string, error) {
	d, e := bridge(raw)
	if e != nil || number(d["sequence"]) < 12 {
		return "", badTransfer
	}
	if d["state"] == "waiting" {
		return "", nil
	}
	docs, h := object(d["documents"]), object(d["sha256"])
	previous, _ := d["previous"].(string)
	if d["state"] != "ready" || !validPin.MatchString(previous) || len(docs) != len(required) || len(h) != len(required) || h["policy"] != policy {
		return "", badTransfer
	}
	var cp string
	for _, k := range required {
		text, _ := docs[k].(string)
		data, e := base64.StdEncoding.Strict().DecodeString(text)
		if e != nil || len(data) == 0 || digest(data) != h[k] {
			return "", badTransfer
		}
		if k == "backup" {
			cp, _ = decode(data)["checkpoint_id"].(string)
		}
	}
	if !checkpointName.MatchString(cp) {
		return "", badTransfer
	}
	return cp, nil
}

func (p Preparation) Store(folder string, out map[string][]byte) error {
	if len(out) != 13 {
		return badTransfer
	}
	der, err := x509.MarshalPKIXPublicKey(p.Trust.Owner)
	if err != nil {
		return err
	}
	files := map[string][]byte{"owner.pub.pem": pem.EncodeToMemory(&pem.Block{Type: "PUBLIC KEY", Bytes: der})}
	names := []string{"owner.pub.pem"}
	for _, k := range append(append([]string{}, required...), "owner_lock", "request", "renewal", "authority-job") {
		if len(out[k]) == 0 {
			return badTransfer
		}
		files[k+".json"] = out[k]
		names = append(names, k+".json")
	}
	return commitInputs(folder, names, files)
}

// Commit the job marker last. A partial set may only be completed with
// identical documents. A completed set may never be repaired in place.
func commitInputs(folder string, names []string, files map[string][]byte) error {
	entries, err := os.ReadDir(folder)
	if err != nil {
		return err
	}
	for _, entry := range entries {
		name := entry.Name()
		expected, ok := files[name]
		if !ok || name == "authority-job.json" && len(entries) != len(files) {
			return badTransfer
		}
		st, e := entry.Info()
		if e != nil || !st.Mode().IsRegular() || st.Mode().Perm()&0077 != 0 || st.Size() != int64(len(expected)) || st.Sys().(*syscall.Stat_t).Nlink != 1 || st.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) {
			return badTransfer
		}
		b, e := os.ReadFile(filepath.Join(folder, name))
		if e != nil || !bytes.Equal(b, expected) {
			return badTransfer
		}
	}
	for _, name := range names {
		if err := storeOnce(folder, name, files[name]); err != nil {
			return err
		}
	}
	return nil
}
