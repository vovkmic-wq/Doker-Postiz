// Read-only scheduling decision for the existing VM113 checkpoint timer.
package main

import (
	"bytes"
	"crypto/ed25519"
	"crypto/x509"
	"encoding/json"
	"encoding/pem"
	"errors"
	"fmt"
	"io"
	"news113/storage-scan/renewal"
	"os"
	"strings"
	"syscall"
	"time"
)

const rootPath = "/srv/max-postiz-e1/news-ru-storage-observation-v2"
const statePath = "admission/cycle-pins-state.json"

var badRead = errors.New("NEWS_BACKUP_INPUT_INVALID")

func readFile(root *os.Root, name string) ([]byte, error) {
	dir, base, ok := strings.Cut(name, "/")
	if !ok || dir == "" || dir == "." || dir == ".." || base == "" || base == "." || base == ".." || strings.Contains(base, "/") {
		return nil, badRead
	}
	top, e := root.Open(".")
	if e != nil {
		return nil, badRead
	}
	defer top.Close()
	const flags = syscall.O_RDONLY | syscall.O_CLOEXEC | syscall.O_NOFOLLOW | syscall.O_NONBLOCK
	d, e := syscall.Openat(int(top.Fd()), dir, flags|syscall.O_DIRECTORY, 0)
	if e != nil {
		return nil, badRead
	}
	defer syscall.Close(d)
	fd, e := syscall.Openat(d, base, flags, 0)
	if e != nil {
		return nil, badRead
	}
	f := os.NewFile(uintptr(fd), base)
	defer f.Close()
	st, e := f.Stat()
	if e != nil || !st.Mode().IsRegular() || st.Size() < 1 || st.Size() > 1<<20 {
		return nil, badRead
	}
	data, e := io.ReadAll(io.LimitReader(f, 1<<20+1))
	if e != nil || int64(len(data)) != st.Size() {
		return nil, badRead
	}
	return data, nil
}
func key(raw []byte) ed25519.PublicKey {
	b, tail := pem.Decode(raw)
	if b == nil || b.Type != "PUBLIC KEY" || len(tail) != 0 {
		return nil
	}
	v, _ := x509.ParsePKIXPublicKey(b.Bytes)
	k, _ := v.(ed25519.PublicKey)
	return k
}
func trustState(raw []byte) (renewal.Trust, error) {
	var t renewal.Trust
	dec := json.NewDecoder(bytes.NewReader(raw))
	tok, e := dec.Token()
	if e != nil || tok != json.Delim('{') {
		return t, badRead
	}
	seen := map[string]bool{}
	for dec.More() {
		tok, e = dec.Token()
		name, ok := tok.(string)
		if e != nil || !ok || seen[name] {
			return t, badRead
		}
		seen[name] = true
		switch name {
		case "sequence":
			e = dec.Decode(&t.Sequence)
		case "manifest_sha256":
			e = dec.Decode(&t.ManifestHash)
		default:
			var discard json.RawMessage
			e = dec.Decode(&discard)
		}
		if e != nil {
			return t, badRead
		}
	}
	if tok, e = dec.Token(); e != nil || tok != json.Delim('}') {
		return t, badRead
	}
	if _, e = dec.Token(); e != io.EOF || t.Sequence < 1 || len(t.ManifestHash) != 64 {
		return t, badRead
	}
	return t, nil
}

type decision struct {
	Sequence   int64                  `json:"sequence"`
	Hash       string                 `json:"manifest_sha256"`
	Checkpoint string                 `json:"checkpoint_id"`
	Start      time.Time              `json:"start"`
	Deadline   time.Time              `json:"deadline"`
	Switch     time.Time              `json:"switch_by"`
	Budget     int64                  `json:"budget_seconds"`
	Retry      int64                  `json:"retry_seconds"`
	Projected  int64                  `json:"projected_bytes"`
	Rate       int64                  `json:"rate_bytes_per_second"`
	Slack      float64                `json:"slack_seconds"`
	Warn       bool                   `json:"warn"`
	Action     string                 `json:"action"`
	Status     string                 `json:"status"`
	Diagnostic renewal.RenewalWarning `json:"diagnostic"`
}

func decide(w renewal.Window, now time.Time, verified bool) decision {
	action := "wait"
	if verified {
		action = "continue"
	} else if !now.Before(w.Start) {
		action = "start"
	}
	slack := w.Deadline.Sub(now).Seconds() - float64(w.Budget)
	status := w.Status(now, verified)
	return decision{Start: w.Start.UTC(), Deadline: w.Deadline.UTC(), Switch: w.SwitchBy.UTC(), Budget: w.Budget, Retry: w.Retry, Projected: w.Projected, Rate: w.Rate, Slack: slack, Warn: status != "OK" || slack <= 300, Action: action, Status: status}
}
func schedule(read func(string) ([]byte, error), now time.Time, verified bool) (decision, error) {
	files := map[string][]byte{}
	for _, name := range []string{statePath, "pins-trust/policy.pub.pem", "pins-trust/verifier.pub.pem", "pins/cycle-pins.json", "pins/renewal.json", "admission/policy.json", "pins/backup.json", "pins/restore.json"} {
		raw, e := read(name)
		if e != nil {
			return decision{}, badRead
		}
		files[name] = raw
	}
	t, e := trustState(files[statePath])
	if e != nil {
		return decision{}, e
	}
	t.Owner = key(files["pins-trust/policy.pub.pem"])
	t.Verifier = key(files["pins-trust/verifier.pub.pem"])
	b := renewal.Bundle{Manifest: files["pins/cycle-pins.json"], Renewal: files["pins/renewal.json"], Policy: files["admission/policy.json"], Backup: files["pins/backup.json"], Restore: files["pins/restore.json"]}
	w, e := renewal.Inspect(b, t, now)
	if e != nil {
		return decision{}, e
	}
	var backup struct {
		ID string `json:"checkpoint_id"`
	}
	if json.Unmarshal(b.Backup, &backup) != nil || backup.ID == "" {
		return decision{}, badRead
	}
	for _, name := range []string{"pins/cycle-pins.json", statePath} {
		raw, e := read(name)
		if e != nil || !bytes.Equal(raw, files[name]) {
			return decision{}, errors.New("NEWS_BACKUP_GENERATION_CHANGED")
		}
	}
	d := decide(w, now, verified)
	d.Diagnostic = w.Warning(now, renewal.RenewalProgress{Verified: verified})
	d.Sequence = t.Sequence
	d.Hash = t.ManifestHash
	d.Checkpoint = backup.ID
	return d, nil
}
func run() error {
	if len(os.Args) >= 2 && os.Args[1] == "restore-recheck" {
		return restoreRecheck(os.Args[2:])
	}
	if len(os.Args) == 2 && os.Args[1] == "binding-check" {
		return bindingCheck()
	}
	if len(os.Args) == 2 && (os.Args[1] == "verify-current" || os.Args[1] == "verify-next") {
		return verifyCLI(os.Args[1] == "verify-current")
	}
	if len(os.Args) == 2 && os.Args[1] == "restore-check" {
		return restoreCheck()
	}
	if len(os.Args) == 2 && (os.Args[1] == "inputs-next" || os.Args[1] == "inputs-check") {
		return inputs(os.Args[1] == "inputs-check")
	}
	if len(os.Args) == 2 && (os.Args[1] == "checkpoint" || os.Args[1] == "checkpoint-probe") {
		return checkpoint(os.Args[1] == "checkpoint-probe")
	}
	if len(os.Args) == 2 && (os.Args[1] == "copy-next" || os.Args[1] == "copy-check") {
		return copyCLI(os.Args[1] == "copy-check")
	}
	if len(os.Args) == 2 && (os.Args[1] == "switch" || os.Args[1] == "switch-probe") {
		return switchLive(os.Args[1] == "switch-probe")
	}
	if len(os.Args) == 2 && (os.Args[1] == "inspect" || os.Args[1] == "receive") {
		return receive(os.Args[1] == "inspect")
	}
	if len(os.Args) == 2 && os.Args[1] == "--monitor" {
		return monitor()
	}
	if len(os.Args) > 2 || len(os.Args) == 2 && os.Args[1] != "--verified-successor" {
		return errors.New("NEWS_BACKUP_ARGUMENT_INVALID")
	}
	root, e := os.OpenRoot(rootPath)
	if e != nil {
		return badRead
	}
	defer root.Close()
	d, e := schedule(func(name string) ([]byte, error) { return readFile(root, name) }, time.Now().UTC(), len(os.Args) == 2)
	if e != nil {
		return e
	}
	return json.NewEncoder(os.Stdout).Encode(d)
}
func main() {
	if e := run(); e != nil {
		fmt.Fprintln(os.Stderr, e)
		os.Exit(1)
	}
}
