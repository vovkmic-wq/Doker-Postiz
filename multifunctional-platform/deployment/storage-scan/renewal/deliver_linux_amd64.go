package renewal

import (
	"bytes"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"syscall"
	"time"
)

// StageNext runs after the issuer. The only write to VM113 is a digest-bound,
// idempotent stage operation. An existing intent may never change its bytes.
func StageNext(root, policyHash string, fetch Fetch, send func([]byte) ([]byte, error), now time.Time) (string, error) {
	raw, err := fetch("next-docs")
	if err != nil {
		return "", err
	}
	next, err := bridge(raw)
	if err != nil {
		return "", err
	}
	seq := number(next["sequence"])
	if seq < 12 {
		return "", badStage
	}
	if next["state"] == "waiting" {
		return fmt.Sprintf("WAITING %d", seq), nil
	}
	previous, _ := next["previous"].(string)
	hashes := object(next["sha256"])
	if next["state"] != "ready" || hashes["policy"] != policyHash || !shaPattern.MatchString(previous) || len(hashes) != len(required) {
		return "", badStage
	}
	docs := object(next["documents"])
	get := func(key string) []byte {
		text, _ := docs[key].(string)
		data, e := base64.StdEncoding.Strict().DecodeString(text)
		if e != nil || len(data) == 0 || digest(data) != hashes[key] {
			return nil
		}
		return data
	}
	cp, _ := decode(get("backup"))["checkpoint_id"].(string)
	if !checkpointName.MatchString(cp) {
		return "", badStage
	}
	path := filepath.Join(root, cp)
	for _, name := range []string{"", "documents", "archive", "transfer.json", "final"} {
		p := filepath.Join(path, name)
		resolved, e := filepath.EvalSymlinks(p)
		if e != nil || resolved != p {
			return "", badStage
		}
		st, e := os.Stat(p)
		if e != nil || st.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) || st.Mode().Perm()&0077 != 0 {
			return "", badStage
		}
		if name == "transfer.json" {
			if !st.Mode().IsRegular() || st.Size() > 65536 || st.Sys().(*syscall.Stat_t).Nlink != 1 {
				return "", badStage
			}
		} else if !st.IsDir() {
			return "", badStage
		}
	}
	receipt, e := os.ReadFile(filepath.Join(path, "transfer.json"))
	if e != nil {
		return "", badStage
	}
	got, e := bridge(receipt)
	if e != nil || got["checkpoint"] != cp || got["previous"] != previous || number(got["sequence"]) != seq || !bytes.Equal(canonical(got["sha256"]), canonical(hashes)) {
		return "", badStage
	}
	dir, e := os.Open(path)
	if e != nil {
		return "", badStage
	}
	defer dir.Close()
	stage, e := LoadStage(dir, cp, seq, previous)
	if e != nil {
		return "", e
	}
	var files map[string][]byte
	if json.Unmarshal(stage.payload, &files) != nil {
		return "", badStage
	}
	manifest := decode(files["cycle-pins"])
	if object(manifest["pins"])["policy"] != policyHash || !bytes.Equal(files["backup"], get("backup")) || !bytes.Equal(files["restore"], get("restore")) ||
		stamp(manifest["issued_at"]).IsZero() || stamp(manifest["issued_at"]).After(now) || !now.Before(stamp(manifest["expires_at"])) {
		return "", badStage
	}
	proof, e := fetch("evidence")
	if e != nil {
		return "", e
	}
	evidence, e := bridge(proof)
	if e != nil {
		return "", e
	}
	text, _ := evidence["cycle-pins"].(string)
	accepted, e := base64.StdEncoding.Strict().DecodeString(text)
	if e != nil {
		return "", badStage
	}
	if digest(accepted) == stage.digest {
		return fmt.Sprintf("VM113 already_present %d", stage.Sequence), nil
	}
	if digest(accepted) != manifest["previous_manifest_sha256"] || number(decode(accepted)["sequence"]) != seq || decode(accepted)["renewal_sha256"] != previous {
		return "", badStage
	}
	result, e := stage.deliver(path, send)
	if e != nil {
		return "", e
	}
	return fmt.Sprintf("VM113 %s %d", result, stage.Sequence), nil
}

func (s Staging) deliver(path string, send func([]byte) ([]byte, error)) (string, error) {
	identity := canonical(document{"digest": s.digest, "payload": digest(s.payload), "sequence": s.Sequence})
	_, prior := os.Lstat(filepath.Join(path, "stage-intent.json"))
	if prior != nil && !os.IsNotExist(prior) {
		return "", prior
	}
	if err := storeOnce(path, "stage-intent.json", identity); err != nil {
		return "", err
	}
	if _, err := os.Lstat(filepath.Join(path, "stage-ack.json")); err == nil {
		if err = storeOnce(path, "stage-ack.json", identity); err != nil {
			return "", err
		}
		return "receipt_verified", nil
	} else if !os.IsNotExist(err) {
		return "", err
	}
	if prior == nil {
		return "", ErrStageUnknown
	}
	result, err := s.Send(send)
	if err != nil {
		return "", err
	}
	if err = storeOnce(path, "stage-ack.json", identity); err != nil {
		return "", ErrStageUnknown
	}
	return result, nil
}
