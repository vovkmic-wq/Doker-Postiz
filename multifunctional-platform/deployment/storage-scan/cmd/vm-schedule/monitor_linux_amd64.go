package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"time"
)

const jobs = "/srv/max-postiz-e1/news113-renewal-cycle-020986c95f9e"

func sum(b []byte) string { return fmt.Sprintf("%x", sha256.Sum256(b)) }

// Only the archive verifier's completion report advances the diagnostic.
// It never authorizes a new operation.
func restored(j *os.Root, prior string, seq int64) (bool, error) {
	raw, e := readFile(j, "job-"+prior+"/archive-verified.json")
	if e != nil {
		_, e = j.Lstat("job-" + prior + "/archive-verified.json")
		if errors.Is(e, os.ErrNotExist) {
			return false, nil
		}
		return false, badRead
	}
	var a struct {
		Previous, State, Backup, Restore, Checkpoint string
		Sequence                                     int64
		Components                                   int
	}
	if json.Unmarshal(raw, &a) != nil || a.Previous != prior || a.State != "verified" || a.Sequence != seq || a.Components != 14 || a.Checkpoint == "" {
		return false, badRead
	}
	job, e := j.OpenRoot("job-" + prior)
	if e != nil {
		return false, badRead
	}
	defer job.Close()
	for name, want := range map[string]string{"backup": a.Backup, "restore": a.Restore} {
		b, e := readFile(job, "inputs/"+name+".json")
		var doc struct {
			ID string `json:"checkpoint_id"`
		}
		if e != nil || sum(b) != want || json.Unmarshal(b, &doc) != nil || doc.ID != a.Checkpoint {
			return false, badRead
		}
	}
	return true, nil
}
func observe(root, j *os.Root, now time.Time) (decision, error) {
	read := func(n string) ([]byte, error) { return readFile(root, n) }
	raw, e := read("pins/renewal.json")
	if e != nil {
		return decision{}, e
	}
	d, e := schedule(read, now, false)
	if e != nil {
		return decision{}, e
	}
	ok, e := restored(j, sum(raw), d.Sequence)
	if e != nil {
		return decision{}, e
	}
	if ok {
		d, e = schedule(read, now, true)
		if e != nil {
			return decision{}, e
		}
	}
	after, e := read("pins/renewal.json")
	if e != nil || !bytes.Equal(raw, after) {
		return decision{}, badRead
	}
	return d, nil
}
func report(path string, d decision, err error) error {
	a := d.Diagnostic
	if err != nil {
		a.Code = "PROBE_FAILED"
		a.Stage = "probe"
		a.Urgent = true
		a.Action = "Проверьте доступность манифеста и квитанций VM113."
	}
	key := fmt.Sprintf("%d %s %s %t", d.Sequence, a.Code, a.Stage, a.Urgent)
	if a.Code == "OK" {
		key = "OK"
	}
	prev, e := os.ReadFile(path)
	if e != nil && !errors.Is(e, os.ErrNotExist) {
		return e
	}
	if string(prev) == key {
		return nil
	}
	if key == "OK" {
		if len(prev) > 0 {
			fmt.Println("<5>NEWS RU RENEWAL RECOVERED", d.Sequence)
		}
	} else {
		fmt.Printf("<3>NEWS RU RENEWAL %s %s\n", key, a.Action)
	}
	f, e := os.CreateTemp(filepath.Dir(path), ".renewal-*")
	if e != nil {
		return e
	}
	defer os.Remove(f.Name())
	_, e = f.WriteString(key)
	closeErr := f.Close()
	if e != nil {
		return e
	}
	if closeErr != nil {
		return closeErr
	}
	return os.Rename(f.Name(), path)
}
func monitor() error {
	path := "/run/news113-renewal-watch/status"
	r, e := os.OpenRoot(rootPath)
	if e != nil {
		return report(path, decision{}, e)
	}
	defer r.Close()
	j, e := os.OpenRoot(jobs)
	if e != nil {
		return report(path, decision{}, e)
	}
	defer j.Close()
	d, e := observe(r, j, time.Now().UTC())
	return report(path, d, e)
}
