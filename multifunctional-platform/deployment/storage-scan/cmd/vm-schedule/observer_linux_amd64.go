package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"syscall"
)

type observerRow struct {
	Artifact string `json:"artifact"`
	Hash     string `json:"sha256"`
	ID       string `json:"component_id"`
	Size     int64  `json:"byte_length"`
}
type observerPlan struct {
	CP                    string        `json:"checkpoint_id"`
	Instance              string        `json:"instance_id"`
	Rows                  []observerRow `json:"components"`
	softBytes, softInodes int64
}

var artifactName = regexp.MustCompile("^[a-z0-9.-]{1,100}$")
var observerDigest = regexp.MustCompile("^[a-f0-9]{64}$")

func parseObserver(policy, backup []byte) (observerPlan, error) {
	var rules struct {
		Mandate struct {
			Components []string
			Rules      struct {
				Volumes []struct {
					Path   string `json:"mount_path"`
					ID     string `json:"volume_id"`
					Bytes  int64  `json:"soft_free_bytes"`
					Inodes int64  `json:"soft_free_inodes"`
				}
			}
		}
	}
	var p observerPlan
	if switchObject(policy) == nil || switchObject(backup) == nil || json.Unmarshal(policy, &rules) != nil || json.Unmarshal(backup, &p) != nil || p.Instance != "news-ru-production-vm113" || !cpName.MatchString(p.CP) || len(p.Rows) != 14 || len(rules.Mandate.Components) != 14 {
		return p, badRead
	}
	for _, v := range rules.Mandate.Rules.Volumes {
		if v.Path == archive && v.ID == "checkpoint-archive" {
			if p.softBytes != 0 || v.Bytes <= 0 || v.Inodes <= 0 {
				return p, badRead
			}
			p.softBytes, p.softInodes = v.Bytes, v.Inodes
		}
	}
	if p.softBytes == 0 {
		return p, badRead
	}
	ids, names := map[string]bool{}, map[string]bool{}
	for _, id := range rules.Mandate.Components {
		ids[id] = true
	}
	var size int64
	for _, row := range p.Rows {
		if row.ID == "" || !ids[row.ID] || names[row.Artifact] || row.Artifact == "." || row.Artifact == ".." || !artifactName.MatchString(row.Artifact) || !observerDigest.MatchString(row.Hash) || row.Size < 1 || row.Size > (1<<60)-size-4096 {
			return p, badRead
		}
		size += row.Size + 4096
		delete(ids, row.ID)
		names[row.Artifact] = true
	}
	return p, nil
}
func observerBackup(prev string, seq int64) ([]byte, error) {
	dir := jobs + "/job-" + prev
	st, e := os.Lstat(dir)
	if errors.Is(e, os.ErrNotExist) {
		return nil, nil
	}
	if e != nil || !st.IsDir() || st.Sys().(*syscall.Stat_t).Uid != 0 || st.Mode().Perm()&0077 != 0 {
		return nil, badRead
	}
	raw, e := switchInputs([]string{dir + "/archive-verified.json", dir + "/inputs/manifest.json", dir + "/inputs/backup.json", dir + "/inputs/restore.json"})
	if e != nil {
		return nil, e
	}
	report, manifest := switchObject(raw[0]), switchObject(raw[1])
	cp, _ := switchObject(raw[2])["checkpoint_id"].(string)
	if len(raw[0]) > 2048 || report["state"] != "verified" || report["previous"] != prev || report["sequence"] != json.Number(fmt.Sprint(seq)) || report["components"] != json.Number("14") || report["checkpoint"] != cp || switchObject(raw[3])["checkpoint_id"] != cp || report["backup"] != sum(raw[2]) || report["restore"] != sum(raw[3]) || manifest["backup"] != sum(raw[2]) {
		return nil, badRead
	}
	return raw[2], nil
}
func observerCopy(current bool) (string, error) {
	root, e := os.OpenRoot(rootPath)
	if e != nil {
		return "", e
	}
	defer root.Close()
	v, old, e := loadReceiver(root)
	if e != nil {
		return "", e
	}
	lock, e := observerLock(jobs + "/observer-copy.lock")
	if e != nil {
		return "", e
	}
	defer lock.Close()
	d, e := switchDir(archive, false)
	if e != nil {
		return "", e
	}
	defer d.Close()
	before, e := d.Stat()
	if e != nil {
		return "", e
	}
	prev := sum(v.Previous.Renewal)
	backup := v.Previous.Backup
	if !current {
		backup, e = observerBackup(prev, v.Trust.Sequence)
		if e != nil || backup == nil {
			return "", e
		}
	}
	recheck := func() error {
		now, e := os.Stat(archive)
		if e != nil || !os.SameFile(before, now) {
			return badRead
		}
		if real, e := filepath.EvalSymlinks(rootPath); e != nil || real != rootPath {
			return badRead
		}
		live, e := os.OpenRoot(rootPath)
		if e != nil {
			return badRead
		}
		defer live.Close()
		_, files, e := loadReceiver(live)
		if e != nil || !sameSet(old, files) {
			return errors.New("COPY_CONTEXT_CHANGED")
		}
		if !current {
			next, e := observerBackup(prev, v.Trust.Sequence)
			if e != nil || !bytes.Equal(backup, next) {
				return errors.New("COPY_EVIDENCE_CHANGED")
			}
		}
		return nil
	}
	if e = recheck(); e != nil {
		return "", e
	}
	p, e := parseObserver(v.Previous.Policy, backup)
	if e != nil {
		return "", e
	}
	room := observerRoom(int(d.Fd()), p.softBytes, p.softInodes)
	if e = observerFiles(d, p.CP, p.Rows, current, room, recheck); e != nil {
		return "", e
	}
	if e = recheck(); e != nil {
		return "", e
	}
	return p.CP, nil
}
func copyCLI(current bool) error {
	cp, e := observerCopy(current)
	if e != nil {
		return e
	}
	if cp == "" {
		fmt.Println("WAITING")
	} else {
		fmt.Println("OBSERVER_COPY_READY", cp)
	}
	return nil
}
