package main

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/x509"
	"encoding/base64"
	"encoding/pem"
	"fmt"
	"io"
	"news113/storage-scan/renewal"
	"os"
	"syscall"
	"time"
)

func readPinned(path string, max int64, private bool) ([]byte, error) {
	fd, e := syscall.Open(path, syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_NONBLOCK|syscall.O_RDONLY, 0)
	if e != nil {
		return nil, invalid
	}
	f := os.NewFile(uintptr(fd), path)
	defer f.Close()
	var s syscall.Stat_t
	if syscall.Fstat(fd, &s) != nil || s.Mode&syscall.S_IFMT != syscall.S_IFREG || s.Size < 1 || s.Size > max || private && (s.Uid != 0 || s.Mode&0077 != 0 || s.Nlink != 1) {
		return nil, invalid
	}
	data, e := io.ReadAll(io.LimitReader(f, max+1))
	if e != nil || int64(len(data)) != s.Size {
		return nil, invalid
	}
	return data, nil
}
func privateKey(path string, pub ed25519.PublicKey) (ed25519.PrivateKey, error) {
	data, e := readPinned(path, 65536, true)
	if e != nil {
		return nil, e
	}
	defer clear(data)
	block, rest := pem.Decode(data)
	if block == nil || block.Type != "PRIVATE KEY" || len(rest) != 0 {
		return nil, invalid
	}
	defer clear(block.Bytes)
	k, e := x509.ParsePKCS8PrivateKey(block.Bytes)
	key, ok := k.(ed25519.PrivateKey)
	if e != nil || !ok || !bytes.Equal(key.Public().(ed25519.PublicKey), pub) {
		return nil, invalid
	}
	return key, nil
}
func prepareJob(preflight bool) error {
	now := time.Now().UTC().Truncate(time.Microsecond)
	data, e := io.ReadAll(io.LimitReader(os.Stdin, 800001))
	if e != nil {
		return invalid
	}
	verifier, e := base64.StdEncoding.Strict().DecodeString(os.Getenv("VERIFIER_PUBLIC"))
	if e != nil {
		return invalid
	}
	generation, e := base64.StdEncoding.Strict().DecodeString(os.Getenv("GENERATION_PUBLIC"))
	if e != nil || len(generation) != 32 {
		return invalid
	}
	policy, e := readPinned("/docs/policy.json", 16<<20, false)
	if e != nil {
		return invalid
	}
	prev, trust, _, e := renewal.ReadEvidence(data, policy, os.Getenv("POLICY_SHA256"), verifier, now)
	if e != nil {
		return e
	}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	snap, e := readOnly(ctx, "/ledger/ledger.sqlite3", generation)
	if e != nil || snap.Pending != 0 || snap.Last < 1 {
		return invalid
	}
	key, e := privateKey("/renewal.pem", verifier)
	if e != nil {
		return invalid
	}
	defer clear(key)
	if preflight {
		fmt.Printf("READY generation=%d last=%d\n", trust.Sequence, snap.Last)
		return nil
	}
	archive, e := os.Open("/archive")
	if e != nil {
		return invalid
	}
	defer archive.Close()
	docs := map[string][]byte{}
	for _, name := range []string{"policy", "backup", "restore", "capture", "capture_plan", "roster", "deployment", "source_runtime", "restored_runtime"} {
		b, e := readPinned("/docs/"+name+".json", 16<<20, false)
		if e != nil {
			return invalid
		}
		docs[name] = b
	}
	transfer, e := readPinned("/transfer.json", 65536, false)
	if e != nil {
		return invalid
	}
	p := renewal.Preparation{Previous: prev, Trust: trust, Head: snap.Head, Archive: os.Getenv("ARCHIVE_UUID"), Floor: snap.Last + 1, Generation: generation, Issued: now, Now: now}
	result, e := p.PrepareMounted(archive, docs, transfer, func(raw []byte) ([]byte, error) { return ed25519.Sign(key, raw), nil })
	if e != nil {
		return e
	}
	if e = p.Store("/out", result); e != nil {
		return e
	}
	fmt.Printf("PREPARED previous=%d floor=%d\n", trust.Sequence, p.Floor)
	return nil
}
