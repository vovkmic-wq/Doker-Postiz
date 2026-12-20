package main

import (
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"database/sql"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestLedger(t *testing.T) {
	for _, mode := range []string{"genesis", "missing", "wrong_scope", "foreign_schema", "orphan", "bad_request", "wrong_version"} {
		t.Run(mode, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "ledger.sqlite3")
			key, _, _ := ed25519.GenerateKey(nil)
			if mode != "missing" {
				db, e := sql.Open("sqlite", path)
				if e != nil {
					t.Fatal(e)
				}
				exec := func(q string) {
					if _, e := db.Exec(q); e != nil {
						t.Fatal(e)
					}
				}
				exec(strings.TrimSpace(pairSQL))
				exec(strings.TrimSpace(slotSQL))
				exec("PRAGMA user_version=1")
				exec("PRAGMA application_id=0x534F4731")
				switch mode {
				case "wrong_scope":
					exec("PRAGMA application_id=1")
				case "foreign_schema":
					exec("CREATE VIEW surprise AS SELECT * FROM generation_slots")
				case "orphan":
					exec("PRAGMA foreign_keys=OFF")
					exec("INSERT INTO generation_slots VALUES('authority','instance','news',1,'missing','source',NULL)")
				case "bad_request":
					exec("INSERT INTO issued_pairs VALUES('r','key','instance','news',1,2,'hash',X'00','reserved','head',NULL,NULL,'now')")
				case "wrong_version":
					exec("PRAGMA user_version=2")
				}
				if e = db.Close(); e != nil {
					t.Fatal(e)
				}
			}
			snap, e := readOnly(context.Background(), path, key)
			if mode == "genesis" {
				expected := fmt.Sprintf("%x", sha256.Sum256([]byte(`{"generations":[],"pairs":[],"schema":"storage-owner-generation-ledger-head-v1"}`)))
				if e != nil || snap.Head != expected || snap.Pairs != 0 {
					t.Fatal(snap, e)
				}
			} else if e == nil {
				t.Fatal(mode)
			}
			if mode == "missing" {
				if _, err := os.Stat(path); !os.IsNotExist(err) {
					t.Fatal("created database")
				}
			}
		})
	}
}
