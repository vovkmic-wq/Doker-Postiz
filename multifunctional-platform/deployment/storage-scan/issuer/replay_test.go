package main

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"database/sql"
	"encoding/base64"
	"encoding/json"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestReplayLedger(t *testing.T) {
	src := os.Getenv("NEWS_TEST_LEDGER")
	if src == "" {
		t.Skip("requires retained ledger")
	}
	key, err := base64.StdEncoding.DecodeString(os.Getenv("NEWS_TEST_OWNER_PUBLIC"))
	if err != nil || len(key) != ed25519.PublicKeySize {
		t.Fatal("public key required")
	}
	ctx := context.Background()
	initial, err := readOnly(ctx, src, key)
	if err != nil || initial.Pending != 0 || initial.Pairs == 0 {
		t.Fatal("historical ledger unavailable", err)
	}
	u := url.URL{Scheme: "file", Path: src, RawQuery: "mode=ro&_pragma=query_only(1)&_pragma=trusted_schema(0)"}
	db, err := sql.Open("sqlite", u.String())
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	rows, err := db.Query("SELECT input_sha256,request_json,result_bytes,reservation_head_sha256 FROM issued_pairs ORDER BY source_sequence")
	if err != nil {
		t.Fatal(err)
	}
	defer rows.Close()
	path := filepath.Join(t.TempDir(), "copy.sqlite3")
	mirror, err := sql.Open("sqlite", path)
	if err != nil {
		t.Fatal(err)
	}
	for _, q := range []string{pairSQL, slotSQL, "PRAGMA user_version=1", "PRAGMA application_id=0x534F4731"} {
		if _, err = mirror.Exec(strings.TrimSpace(q)); err != nil {
			t.Fatal(err)
		}
	}
	if mirror.Close() != nil || os.Chmod(path, 0600) != nil {
		t.Fatal("setup")
	}
	n := 0
	for rows.Next() {
		n++
		var raw, original []byte
		var approved, head string
		if err = rows.Scan(&approved, &raw, &original, &head); err != nil {
			t.Fatal(err)
		}
		w := transaction{path, key, raw, approved}
		reserved, e := w.apply(ctx, "", nil)
		if e != nil || reserved.head != head {
			t.Fatal("reservation", n, e)
		}
		var pair map[string]any
		if json.Unmarshal(original, &pair) != nil {
			t.Fatal("pair")
		}
		calls := 0
		got, e := w.apply(ctx, head, func(body []byte) ([]byte, error) {
			role := []string{"source", "restored"}[calls]
			calls++
			receipt, e := base64.StdEncoding.DecodeString(pair[role+"_receipt_b64"].(string))
			if e != nil {
				t.Fatal(e)
			}
			var d map[string]any
			if json.Unmarshal(receipt, &d) != nil {
				t.Fatal("receipt")
			}
			sig := d["signature"].(map[string]any)["value"].(string)
			delete(d, "signature")
			expected, e := json.Marshal(d)
			if e != nil || !bytes.Equal(body, expected) {
				t.Fatal("changed payload", n, role)
			}
			return base64.StdEncoding.DecodeString(sig)
		})
		if e != nil || !bytes.Equal(got.result, original) || calls != 2 {
			t.Fatal("issuance", n, e)
		}
		recovered, e := w.finish(ctx, func([]byte) ([]byte, error) { t.Fatal("unexpected second signing", n); return nil, invalid })
		if e != nil || !bytes.Equal(recovered, original) {
			t.Fatal("restart", n, e)
		}
	}
	if rows.Err() != nil {
		t.Fatal(rows.Err())
	}
	final, e := readOnly(ctx, path, key)
	if e != nil || final != initial {
		t.Fatal("head differs", e)
	}
	t.Log("verified historical reservations and pairs", n, final.Head)
}
