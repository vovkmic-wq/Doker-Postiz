package main

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"crypto/x509"
	"database/sql"
	"encoding/base64"
	"encoding/json"
	"encoding/pem"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func hash(data []byte) string { return fmt.Sprintf("%x", sha256.Sum256(data)) }
func request(t *testing.T, key ed25519.PublicKey, head, id string, n int64) []byte {
	der, e := x509.MarshalPKIXPublicKey(key)
	if e != nil {
		t.Fatal(e)
	}
	pub := pem.EncodeToMemory(&pem.Block{Type: "PUBLIC KEY", Bytes: der})
	h := hash([]byte("test"))
	scope := map[string]any{"instance_id": "news-ru-production-vm113", "profile": "news", "checkpoint_id": "news-vm113-abcd12345678", "fence_id": "test", "deployment_sha256": h, "owner_lock_sha256": h}
	r := map[string]any{"schema": "storage-owner-generation-issue-request-v1", "authority_key_id": "vm113-owner-generation-v1", "authority_public_key_pem_b64": base64.StdEncoding.EncodeToString(pub), "authority_public_key_sha256": hash(key), "request_id": id, "sequence_floor": n, "expected_ledger_head_sha256": head, "restore_receipt_b64": base64.StdEncoding.EncodeToString([]byte("test"))}
	for i, role := range []string{"source", "restored"} {
		runtime := hash([]byte(role))
		d := map[string]any{"schema": "storage-owner-generation-receipt-v1", "role": role, "sequence": n + int64(i), "runtime_sha256": runtime, "source_receipt_sha256": nil, "restore_receipt_sha256": nil}
		for k, v := range scope {
			d[k] = v
			r["expected_"+k] = v
		}
		r["expected_"+role+"_runtime_sha256"] = runtime
		if i == 0 {
			r["source_payload"] = d
		} else {
			d["restore_receipt_sha256"] = h
			r["restored_payload_template"] = d
		}
	}
	raw, e := json.Marshal(r)
	if e != nil {
		t.Fatal(e)
	}
	return raw
}

func TestReserveCommitRestart(t *testing.T) {
	ctx := context.Background()
	path := filepath.Join(t.TempDir(), "ledger.sqlite3")
	db, e := sql.Open("sqlite", path)
	if e != nil {
		t.Fatal(e)
	}
	for _, q := range []string{pairSQL, slotSQL, "PRAGMA user_version=1", "PRAGMA application_id=0x534F4731"} {
		if _, e = db.Exec(strings.TrimSpace(q)); e != nil {
			t.Fatal(e)
		}
	}
	if db.Close() != nil || os.Chmod(path, 0600) != nil {
		t.Fatal("setup")
	}
	key, sk, _ := ed25519.GenerateKey(nil)
	state := func() Snapshot {
		s, e := readOnly(ctx, path, key)
		if e != nil {
			t.Fatal(e)
		}
		return s
	}
	initial := state()
	job := func(head, id string, n int64) transaction {
		raw := request(t, key, head, id, n)
		return transaction{path, key, raw, hash(raw)}
	}
	w := job(initial.Head, "first", 1)
	calls := 0
	sign := func(raw []byte) ([]byte, error) { calls++; return ed25519.Sign(sk, raw), nil }
	if _, e = w.apply(ctx, initial.Head, sign); e == nil || calls != 0 {
		t.Fatal("signed before reservation")
	}
	reserved, e := w.apply(ctx, "", nil)
	if e != nil {
		t.Fatal(e)
	}
	if s := state(); s.Last != 2 || s.Pending != 1 || s.Head != reserved.head {
		t.Fatal(s)
	}
	if _, e = job(reserved.head, "another", 3).apply(ctx, "", nil); e == nil {
		t.Fatal("second reservation")
	}
	if _, e = w.apply(ctx, initial.Head, sign); e == nil || calls != 0 {
		t.Fatal("stale authorization")
	}
	if _, e = w.apply(ctx, reserved.head, func([]byte) ([]byte, error) { return nil, context.Canceled }); e == nil || state().Head != reserved.head {
		t.Fatal("lost reservation")
	}
	again, e := w.apply(ctx, "", nil)
	if e != nil || again.head != reserved.head {
		t.Fatal(e)
	}
	issued, e := w.apply(ctx, again.head, sign)
	if e != nil {
		t.Fatal(e)
	}
	if s := state(); s.Pending != 0 || s.Last != 2 || s.Head != issued.head || s.Pairs != 1 || len(issued.result) == 0 {
		t.Fatal(s)
	}
	for _, fn := range []func([]byte) ([]byte, error){nil, sign} {
		got, e := w.apply(ctx, again.head, fn)
		if e != nil || !bytes.Equal(got.result, issued.result) || calls != 2 {
			t.Fatal(e, calls)
		}
	}
	if saved, err := w.finish(ctx, sign); err != nil || calls != 2 || !bytes.Equal(saved, issued.result) {
		t.Fatal("lost output recovery", err, calls)
	}
	if _, err := job(issued.head, "gap", 5).finish(ctx, sign); err == nil || calls != 2 {
		t.Fatal("sequence gap accepted")
	}
	for _, other := range []transaction{job(issued.head, "first", 3), job(issued.head, "second", 1), job(initial.Head, "second", 3)} {
		if _, err := other.apply(ctx, "", nil); err == nil {
			t.Fatal("accepted conflicting request")
		}
	}
	if state().Head != issued.head {
		t.Fatal("unexpected mutation")
	}
	// Two callers racing for the same next pair must never both reserve it.
	start := make(chan struct{})
	done := make(chan error, 2)
	for _, id := range []string{"second", "third"} {
		candidate := job(issued.head, id, 3)
		go func() {
			<-start
			_, err := candidate.apply(ctx, "", nil)
			done <- err
		}()
	}
	close(start)
	first, second := <-done, <-done
	if (first == nil) == (second == nil) || state().Pending != 1 || state().Last != 4 {
		t.Fatal("reservation race", first, second)
	}
	if _, err := w.apply(ctx, "", nil); err == nil {
		t.Fatal("obsolete issued pair returned after successor reservation")
	}
}
