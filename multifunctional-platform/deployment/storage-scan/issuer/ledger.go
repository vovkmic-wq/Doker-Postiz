package main

import (
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"database/sql"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	_ "modernc.org/sqlite"
	"net/url"
	"news113/storage-scan/renewal"
	"strings"
)

//go:embed pair_sql.sql
var pairSQL string

//go:embed generation_sql.sql
var slotSQL string
var invalid = errors.New("RENEWAL_LEDGER_INVALID")

type Snapshot struct {
	Head           string
	Pairs, Pending int
	Last           int64
}

func readOnly(ctx context.Context, path string, key ed25519.PublicKey) (Snapshot, error) {
	u := url.URL{Scheme: "file", Path: path, RawQuery: "mode=ro&_pragma=query_only(1)&_pragma=trusted_schema(0)"}
	db, err := sql.Open("sqlite", u.String())
	if err != nil {
		return Snapshot{}, err
	}
	defer db.Close()
	db.SetMaxOpenConns(1)
	tx, err := db.BeginTx(ctx, &sql.TxOptions{ReadOnly: true})
	if err != nil {
		return Snapshot{}, err
	}
	defer tx.Rollback()
	return inspect(ctx, tx, key)
}
func schema(ctx context.Context, tx *sql.Tx) error {
	for query, want := range map[string]string{"PRAGMA application_id": fmt.Sprint(0x534F4731), "PRAGMA user_version": "1", "PRAGMA integrity_check": "ok"} {
		var got string
		if tx.QueryRowContext(ctx, query).Scan(&got) != nil || got != want {
			return invalid
		}
	}
	expected := map[string]string{"issued_pairs": strings.TrimSpace(pairSQL), "generation_slots": strings.TrimSpace(slotSQL)}
	rows, e := tx.QueryContext(ctx, "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name")
	if e != nil {
		return e
	}
	defer rows.Close()
	seen := map[string]bool{}
	for rows.Next() {
		var typ, name, table string
		var script *string
		if rows.Scan(&typ, &name, &table, &script) != nil || seen[name] {
			return invalid
		}
		seen[name] = true
		if _, ok := expected[table]; !ok {
			return invalid
		}
		switch typ {
		case "table":
			if name != table || script == nil || *script != expected[table] {
				return invalid
			}
		case "index":
			if script != nil || name != "sqlite_autoindex_"+table+"_1" && !(table == "generation_slots" && (name == "sqlite_autoindex_generation_slots_2" || name == "sqlite_autoindex_generation_slots_3")) {
				return invalid
			}
		default:
			return invalid
		}
	}
	if rows.Err() != nil || len(seen) != 6 {
		return invalid
	}
	return nil
}
func inspect(ctx context.Context, tx *sql.Tx, key ed25519.PublicKey) (Snapshot, error) {
	var zero, out Snapshot
	if err := schema(ctx, tx); err != nil {
		return zero, err
	}
	rows, err := tx.QueryContext(ctx, "SELECT request_id,authority_key_id,instance_id,profile,source_sequence,restored_sequence,state,input_sha256,request_json,result_bytes,result_sha256,reservation_head_sha256 FROM issued_pairs ORDER BY request_id")
	if err != nil {
		return zero, err
	}
	defer rows.Close()
	pairs, slots := [][]any{}, [][]any{}
	expected := map[int64][]any{}
	for rows.Next() {
		var p renewal.LedgerPair
		if rows.Scan(&p.ID, &p.Authority, &p.Instance, &p.Profile, &p.Source, &p.Restored, &p.State, &p.Input, &p.Request, &p.Result, &p.ResultHash, &p.Reservation) != nil {
			return zero, invalid
		}
		hashes, e := p.Verify(key)
		if e != nil {
			return zero, e
		}
		if p.State == "reserved" {
			out.Pending++
		}
		pairs = append(pairs, []any{p.ID, p.Input, p.State, p.ResultHash})
		expected[p.Source] = []any{p.Authority, p.Instance, p.Profile, p.Source, p.ID, "source", hashes[0]}
		expected[p.Restored] = []any{p.Authority, p.Instance, p.Profile, p.Restored, p.ID, "restored", hashes[1]}
	}
	if rows.Err() != nil || len(expected) != len(pairs)*2 {
		return zero, invalid
	}
	slotsRows, err := tx.QueryContext(ctx, "SELECT authority_key_id,instance_id,profile,sequence,request_id,role,receipt_sha256 FROM generation_slots ORDER BY authority_key_id,instance_id,profile,sequence")
	if err != nil {
		return zero, err
	}
	defer slotsRows.Close()
	for slotsRows.Next() {
		var auth, instance, profile, id, role string
		var seq int64
		var h *string
		if slotsRows.Scan(&auth, &instance, &profile, &seq, &id, &role, &h) != nil {
			return zero, invalid
		}
		row := []any{auth, instance, profile, seq, id, role, h}
		got, _ := json.Marshal(row)
		want, _ := json.Marshal(expected[seq])
		if string(got) != string(want) {
			return zero, invalid
		}
		delete(expected, seq)
		slots = append(slots, row)
		out.Last = max(out.Last, seq)
	}
	if slotsRows.Err() != nil || len(expected) != 0 {
		return zero, invalid
	}
	data, err := json.Marshal(map[string]any{"schema": "storage-owner-generation-ledger-head-v1", "pairs": pairs, "generations": slots})
	if err != nil {
		return zero, err
	}
	out.Head = fmt.Sprintf("%x", sha256.Sum256(data))
	out.Pairs = len(pairs)
	return out, nil
}
