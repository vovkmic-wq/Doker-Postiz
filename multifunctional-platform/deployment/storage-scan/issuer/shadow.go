package main

import (
	"context"
	"encoding/base64"
	"fmt"
	"io"
	"news113/storage-scan/renewal"
	"os"
	"time"
)

func shadow() error {
	now := time.Now().UTC()
	raw, e := io.ReadAll(io.LimitReader(os.Stdin, 800001))
	if e != nil {
		return invalid
	}
	policy, e := os.ReadFile("/policy.json")
	if e != nil {
		return invalid
	}
	verifier, e := base64.StdEncoding.Strict().DecodeString(os.Getenv("VERIFIER_PUBLIC"))
	if e != nil {
		return invalid
	}
	owner, e := base64.StdEncoding.Strict().DecodeString(os.Getenv("GENERATION_PUBLIC"))
	if e != nil || len(owner) != 32 {
		return invalid
	}
	_, trust, w, e := renewal.ReadEvidence(raw, policy, os.Getenv("POLICY_SHA256"), verifier, now)
	if e != nil {
		return e
	}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	snap, e := readOnly(ctx, "/ledger/ledger.sqlite3", owner)
	if e != nil || snap.Pending != 0 || snap.Last < 1 {
		return invalid
	}
	fmt.Printf("SHADOW generation=%d last=%d pending=%d start=%s switch_by=%s deadline=%s budget=%d status=%s\n", trust.Sequence, snap.Last, snap.Pending, w.Start.Format(time.RFC3339Nano), w.SwitchBy.Format(time.RFC3339Nano), w.Deadline.Format(time.RFC3339Nano), w.Budget, w.Status(now, false))
	return nil
}
