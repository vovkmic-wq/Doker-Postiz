package main

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"news113/storage-scan/renewal"
	"os"
	"time"
)

func sum(data []byte) string { h := sha256.Sum256(data); return hex.EncodeToString(h[:]) }
func public(name string) (ed25519.PublicKey, error) {
	b, e := base64.StdEncoding.Strict().DecodeString(os.Getenv(name))
	if e != nil || len(b) != ed25519.PublicKeySize {
		return nil, invalid
	}
	return b, nil
}
func complete() error {
	return completeAt("/transfer.json")
}
func completeAt(transferPath string) error {
	now := time.Now().UTC().Truncate(time.Microsecond)
	data, e := io.ReadAll(io.LimitReader(os.Stdin, 800001))
	if e != nil {
		return invalid
	}
	verifier, e := public("VERIFIER_PUBLIC")
	if e != nil {
		return e
	}
	generation, e := public("GENERATION_PUBLIC")
	if e != nil {
		return e
	}
	boundary, e := public("BOUNDARY_PUBLIC")
	if e != nil {
		return e
	}
	inputs := map[string][]byte{}
	for _, name := range []string{"policy", "backup", "restore", "capture", "capture_plan", "roster", "deployment", "source_runtime", "restored_runtime", "owner_lock", "request", "renewal", "authority-job"} {
		b, e := readPinned("/inputs/"+name+".json", 16<<20, true)
		if e != nil {
			return invalid
		}
		inputs[name] = b
	}
	prev, trust, _, e := renewal.ReadEvidence(data, inputs["policy"], os.Getenv("POLICY_SHA256"), verifier, now)
	if e != nil {
		return e
	}
	jobPin := os.Getenv("JOB_SHA256")
	if sum(inputs["authority-job"]) != jobPin {
		return invalid
	}
	var job struct {
		Head  string `json:"ledger_head"`
		Floor int64  `json:"sequence_floor"`
	}
	if json.Unmarshal(inputs["authority-job"], &job) != nil || job.Floor < 1 || job.Floor >= 1<<62 {
		return invalid
	}
	transfer, e := readPinned(transferPath, 65536, true)
	if e != nil {
		return invalid
	}
	plan, e := readPinned("/previous/plan.json", 1<<20, true)
	if e != nil {
		return invalid
	}
	var manifest struct {
		Pins map[string]string `json:"pins"`
	}
	if json.Unmarshal(prev.Manifest, &manifest) != nil || manifest.Pins["plan"] != sum(plan) {
		return invalid
	}
	archive, e := os.Open("/archive")
	if e != nil {
		return invalid
	}
	defer archive.Close()
	ownerKey, e := privateKey("/secrets/owner_generation.pem", generation)
	if e != nil {
		return e
	}
	defer clear(ownerKey)
	boundaryKey, e := privateKey("/secrets/checkpoint_boundary.pem", boundary)
	if e != nil {
		return e
	}
	defer clear(boundaryKey)
	verifierKey, e := privateKey("/secrets/renewal_verifier.pem", verifier)
	if e != nil {
		return e
	}
	defer clear(verifierKey)
	path := "/ledger/ledger.sqlite3"
	ctx, cancel := context.WithTimeout(context.Background(), 120*time.Second)
	defer cancel()
	p := renewal.Preparation{Previous: prev, Trust: trust, Head: job.Head, Archive: os.Getenv("ARCHIVE_UUID"), Floor: job.Floor, Generation: generation, Now: now}
	commit := func(raw []byte, approved string) ([]byte, error) {
		w := transaction{path, generation, raw, approved}
		return w.finish(ctx, func(msg []byte) ([]byte, error) { return ed25519.Sign(ownerKey, msg), nil })
	}
	proof, e := p.IssueMounted(archive, inputs, transfer, jobPin, boundary, commit, func(msg []byte) ([]byte, error) { return ed25519.Sign(boundaryKey, msg), nil })
	if e != nil {
		return e
	}
	snap, e := readOnly(ctx, path, generation)
	if e != nil || snap.Pending != 0 || snap.Last != job.Floor+1 {
		return invalid
	}
	if e = proof.StoreIssued("/issued"); e != nil {
		return e
	}
	var existing []byte
	if _, e = os.Lstat("/out/cycle-pins.json"); e == nil {
		existing, e = readPinned("/out/cycle-pins.json", 65536, true)
		if e != nil {
			return e
		}
	} else if !os.IsNotExist(e) {
		return invalid
	}
	p.Now = time.Now().UTC().Truncate(time.Microsecond)
	final, e := p.FinalMounted(archive, inputs, transfer, plan, proof, existing, func(msg []byte) ([]byte, error) { return ed25519.Sign(verifierKey, msg), nil })
	if e != nil {
		return e
	}
	last, e := readOnly(ctx, path, generation)
	if e != nil || last != snap || !bytes.Equal(final["boundary.json"], proof.Boundary) {
		return invalid
	}
	if e = renewal.StoreFinal("/out", final); e != nil {
		return e
	}
	fmt.Printf("ISSUED generation=%d last=%d\n", trust.Sequence+1, last.Last)
	return nil
}
