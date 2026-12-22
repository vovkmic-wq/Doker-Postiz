package main

import (
	"context"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"news113/storage-scan/renewal"
	"os"
	"path/filepath"
	"regexp"
	"syscall"
	"time"
)

func main() {
	if len(os.Args) == 2 && os.Args[1] == "ready" {
		if err := ready(); err != nil {
			fmt.Println("READY_FAILED", err)
			os.Exit(1)
		}
		return
	}
	if len(os.Args) == 3 && os.Args[1] == "prior" {
		data, e := io.ReadAll(io.LimitReader(os.Stdin, 800001))
		policy, pe := readPinned(os.Args[2], 16<<20, false)
		verifier, ke := public("VERIFIER_PUBLIC")
		if e != nil || pe != nil || ke != nil {
			os.Exit(1)
		}
		b, _, _, err := renewal.ReadEvidence(data, policy, os.Getenv("POLICY_SHA256"), verifier, time.Now().UTC())
		var backup struct {
			ID string `json:"checkpoint_id"`
		}
		if err != nil || json.Unmarshal(b.Backup, &backup) != nil || !regexp.MustCompile("^news-vm113-[a-f0-9]{12}$").MatchString(backup.ID) {
			os.Exit(1)
		}
		fmt.Println(backup.ID)
		return
	}
	if len(os.Args) == 2 && os.Args[1] == "complete" {
		if err := complete(); err != nil {
			fmt.Println("ISSUE_FAILED", err)
			os.Exit(1)
		}
		return
	}
	if len(os.Args) == 2 && os.Args[1] == "next" {
		data, e := io.ReadAll(io.LimitReader(os.Stdin, 800001))
		cp, err := renewal.NextCheckpoint(data, os.Getenv("POLICY_SHA256"))
		if e != nil || err != nil {
			os.Exit(1)
		}
		if cp == "" {
			cp = "waiting"
		}
		fmt.Println(cp)
		return
	}
	if len(os.Args) == 2 && (os.Args[1] == "prepare" || os.Args[1] == "preflight") {
		if err := prepareJob(os.Args[1] == "preflight"); err != nil {
			fmt.Println("PREPARE_FAILED", err)
			os.Exit(1)
		}
		return
	}
	if len(os.Args) == 2 && os.Args[1] == "shadow" {
		if err := shadow(); err != nil {
			fmt.Println("SHADOW_INVALID", err)
			os.Exit(1)
		}
		return
	}
	if len(os.Args) != 3 {
		os.Exit(2)
	}
	key, e := base64.StdEncoding.Strict().DecodeString(os.Args[2])
	if e != nil || len(key) != ed25519.PublicKeySize {
		os.Exit(2)
	}
	dir := os.Args[1]
	path := filepath.Join(dir, "ledger", "ledger.sqlite3")
	real, e := filepath.EvalSymlinks(path)
	if e != nil || real != path {
		os.Exit(2)
	}
	fd, e := syscall.Open(filepath.Join(dir, ".issuer.lock"), syscall.O_NOFOLLOW|syscall.O_RDONLY|syscall.O_CLOEXEC, 0)
	if e != nil {
		os.Exit(2)
	}
	defer syscall.Close(fd)
	if syscall.Flock(fd, syscall.LOCK_EX|syscall.LOCK_NB) != nil {
		fmt.Println("LEDGER_BUSY")
		os.Exit(3)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	snap, e := readOnly(ctx, path, key)
	if e != nil {
		fmt.Println("LEDGER_CHECK_FAILED", e)
		os.Exit(1)
	}
	fmt.Printf("head=%s pairs=%d pending=%d last=%d\n", snap.Head, snap.Pairs, snap.Pending, snap.Last)
}
