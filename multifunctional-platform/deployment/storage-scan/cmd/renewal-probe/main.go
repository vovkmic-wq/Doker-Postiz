// Read-only scheduling probe. No signing key, publisher, or service control.
package main

import (
	"crypto/ed25519"
	"crypto/x509"
	"encoding/json"
	"encoding/pem"
	"errors"
	"fmt"
	"io"
	"news113/storage-scan/renewal"
	"os"
	"time"
)

func key(raw []byte) ed25519.PublicKey {
	p, rest := pem.Decode(raw)
	if p == nil || p.Type != "PUBLIC KEY" || len(rest) != 0 {
		return nil
	}
	v, _ := x509.ParsePKIXPublicKey(p.Bytes)
	k, _ := v.(ed25519.PublicKey)
	return k
}
func probe(root *os.Root, now time.Time) (renewal.Window, int64, error) {
	var err error
	read := func(name string) []byte {
		if err != nil {
			return nil
		}
		var f *os.File
		f, err = root.Open(name)
		if err != nil {
			return nil
		}
		defer f.Close()
		var b []byte
		b, err = io.ReadAll(io.LimitReader(f, 1048577))
		if len(b) > 1048576 {
			err = errors.New("RENEWAL_SIZE_INVALID")
		}
		return b
	}
	state := read("admission/cycle-pins-state.json")
	var accepted struct {
		Sequence int64  `json:"sequence"`
		Hash     string `json:"manifest_sha256"`
	}
	if json.Unmarshal(state, &accepted) != nil {
		return renewal.Window{}, 0, errors.New("RENEWAL_STATE_INVALID")
	}
	trust := renewal.Trust{Owner: key(read("pins-trust/policy.pub.pem")), Verifier: key(read("pins-trust/verifier.pub.pem")), Sequence: accepted.Sequence, ManifestHash: accepted.Hash}
	bundle := renewal.Bundle{Manifest: read("pins/cycle-pins.json"), Renewal: read("pins/renewal.json"), Policy: read("admission/policy.json"), Backup: read("pins/backup.json"), Restore: read("pins/restore.json")}
	if string(read("admission/cycle-pins-state.json")) != string(state) || err != nil {
		return renewal.Window{}, 0, errors.New("RENEWAL_READ_UNSTABLE")
	}
	w, e := renewal.Inspect(bundle, trust, now)
	return w, accepted.Sequence, e
}
func main() {
	root, err := os.OpenRoot("/srv/max-postiz-e1/news-ru-storage-observation-v2")
	if err != nil {
		fmt.Fprintln(os.Stderr, "RENEWAL_ROOT_UNAVAILABLE")
		os.Exit(1)
	}
	defer root.Close()
	w, n, err := probe(root, time.Now().UTC())
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if json.NewEncoder(os.Stdout).Encode(struct {
		Sequence int64
		renewal.Window
	}{n, w}) != nil {
		os.Exit(1)
	}
}
