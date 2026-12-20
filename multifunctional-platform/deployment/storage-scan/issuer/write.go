package main

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"database/sql"
	"errors"
	"net/url"
	"news113/storage-scan/renewal"
	"os"
	"path/filepath"
	"syscall"
	"time"
)

var conflict = errors.New("RENEWAL_LEDGER_CONFLICT")
var unknown = errors.New("RENEWAL_LEDGER_COMMIT_UNKNOWN")

type transaction struct {
	path     string
	key      ed25519.PublicKey
	raw      []byte
	approved string
}
type decision struct {
	head   string
	result []byte
}

func sameFile(path string, origin os.FileInfo) bool {
	st, e := os.Lstat(path)
	return e == nil && st.Mode().IsRegular() && st.Mode().Perm() == 0600 && st.Sys().(*syscall.Stat_t).Nlink == 1 && st.Sys().(*syscall.Stat_t).Uid == uint32(os.Geteuid()) && os.SameFile(origin, st)
}
func change(ctx context.Context, tx *sql.Tx, q string, args ...any) error {
	res, e := tx.ExecContext(ctx, q, args...)
	if e != nil {
		return e
	}
	n, e := res.RowsAffected()
	if e != nil || n != 1 {
		return conflict
	}
	return nil
}

// apply reserves when sign is nil. A separate call with the returned head
// commits the pair. Both calls require the caller's exclusive issuer lock.
func (w transaction) apply(ctx context.Context, head string, sign func([]byte) ([]byte, error)) (decision, error) {
	var zero decision
	p, e := renewal.Reservation(w.raw, w.approved, w.key)
	if e != nil {
		return zero, e
	}
	path, e := filepath.EvalSymlinks(w.path)
	if e != nil || path != w.path || !filepath.IsAbs(path) {
		return zero, invalid
	}
	origin, e := os.Lstat(path)
	if e != nil || !sameFile(path, origin) {
		return zero, invalid
	}
	u := url.URL{Scheme: "file", Path: path, RawQuery: "mode=rw&_txlock=immediate&_pragma=trusted_schema(0)&_pragma=foreign_keys(1)&_pragma=synchronous(FULL)&_pragma=busy_timeout(1500)"}
	db, e := sql.Open("sqlite", u.String())
	if e != nil {
		return zero, e
	}
	defer db.Close()
	db.SetMaxOpenConns(1)
	tx, e := db.BeginTx(ctx, nil)
	if e != nil {
		return zero, e
	}
	defer tx.Rollback()
	before, e := inspect(ctx, tx, w.key)
	if e != nil {
		return zero, e
	}
	if !sameFile(path, origin) {
		return zero, invalid
	}
	var existing, result []byte
	var state, reserved string
	e = tx.QueryRowContext(ctx, "SELECT request_json,state,result_bytes,reservation_head_sha256 FROM issued_pairs WHERE request_id=?", p.ID).Scan(&existing, &state, &result, &reserved)
	if e == nil {
		if !bytes.Equal(existing, w.raw) || before.Last != p.Restored {
			return zero, conflict
		}
		if state == "issued" {
			if before.Pending != 0 {
				return zero, conflict
			}
			return decision{before.Head, result}, nil
		}
		if state != "reserved" || before.Pending != 1 || reserved != before.Head {
			return zero, conflict
		}
		if sign == nil {
			return decision{before.Head, nil}, nil
		}
		if head != before.Head {
			return zero, conflict
		}
		issued, err := renewal.IssuePair(existing, w.approved, w.key, sign)
		if err != nil {
			return zero, err
		}
		hashes, err := issued.Verify(w.key)
		if err != nil {
			return zero, err
		}
		result = issued.Result
		if e = change(ctx, tx, "UPDATE issued_pairs SET state='issued',result_bytes=?,result_sha256=? WHERE request_id=? AND state='reserved'", result, *issued.ResultHash, p.ID); e != nil {
			return zero, e
		}
		for i, role := range []string{"source", "restored"} {
			if e = change(ctx, tx, "UPDATE generation_slots SET receipt_sha256=? WHERE request_id=? AND role=? AND receipt_sha256 IS NULL", *hashes[i], p.ID, role); e != nil {
				return zero, e
			}
		}
	} else {
		if e != sql.ErrNoRows {
			return zero, e
		}
		if sign != nil || before.Pending != 0 || p.Reservation != before.Head || p.Source != before.Last+1 {
			return zero, conflict
		}
		if e = change(ctx, tx, "INSERT INTO issued_pairs VALUES(?,?,?,?,?,?,?,?,'reserved',?,NULL,NULL,?)", p.ID, p.Authority, p.Instance, p.Profile, p.Source, p.Restored, p.Input, p.Request, p.Reservation, time.Now().UTC().Format(time.RFC3339Nano)); e != nil {
			return zero, e
		}
		for i, role := range []string{"source", "restored"} {
			if e = change(ctx, tx, "INSERT INTO generation_slots VALUES(?,?,?,?,?,?,NULL)", p.Authority, p.Instance, p.Profile, p.Source+int64(i), p.ID, role); e != nil {
				return zero, e
			}
		}
		after, e := inspect(ctx, tx, w.key)
		if e != nil {
			return zero, e
		}
		if e = change(ctx, tx, "UPDATE issued_pairs SET reservation_head_sha256=? WHERE request_id=?", after.Head, p.ID); e != nil {
			return zero, e
		}
	}
	after, e := inspect(ctx, tx, w.key)
	if e != nil {
		return zero, e
	}
	if !sameFile(path, origin) {
		return zero, invalid
	}
	if tx.Commit() != nil || !sameFile(path, origin) {
		return zero, unknown
	}
	confirmed, e := readOnly(ctx, path, w.key)
	if e != nil || confirmed != after || !sameFile(path, origin) {
		return zero, unknown
	}
	return decision{after.Head, result}, nil
}

// finish is entered under the exclusive issuer lock after the recovery
// evidence was verified. Reconcile a previous commit before signing.
func (w transaction) finish(ctx context.Context, sign func([]byte) ([]byte, error)) ([]byte, error) {
	if sign == nil {
		return nil, invalid
	}
	d, e := w.apply(ctx, "", nil)
	if e != nil {
		return nil, e
	}
	if len(d.result) == 0 {
		d, e = w.apply(ctx, d.head, sign)
		if e != nil {
			return nil, e
		}
	}
	// Read back the committed bytes independently. A failed readback
	// must never trigger a second signature attempt in this invocation.
	got, e := w.apply(ctx, "", nil)
	if e != nil || len(got.result) == 0 || got.head != d.head || !bytes.Equal(got.result, d.result) {
		return nil, unknown
	}
	return got.result, nil
}
