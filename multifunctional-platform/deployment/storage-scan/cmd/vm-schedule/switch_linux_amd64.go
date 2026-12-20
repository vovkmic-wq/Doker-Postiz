package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"syscall"
	"time"
)

const switchArea = jobs + "/switch-journal"

var switchRel = []string{"issuer-inputs/backup.json", "issuer-inputs/restore.json", "issuer-inputs/boundary.json", "issuer-inputs/owner-source.json", "issuer-inputs/owner-restored.json", "issuer-inputs/recovery-plan.json", "pins-trust/context.json", "pins/backup.json", "pins/restore.json", "pins/renewal.json", "runtime.env", "pins/cycle-pins.json"}
var switchKeys = []string{"backup", "restore", "boundary", "owner-source", "owner-restored", "plan", "context", "backup", "restore", "renewal", "", "cycle-pins"}
var cpName = regexp.MustCompile("^news-vm113-[a-f0-9]{12}$")

func readSwitchPath(path string) ([]byte, error) {
	if real, e := filepath.EvalSymlinks(path); e != nil || real != path {
		return nil, badRead
	}
	f, e := os.OpenFile(path, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if e != nil {
		return nil, badRead
	}
	defer f.Close()
	st, e := f.Stat()
	if e != nil || !st.Mode().IsRegular() || st.Sys().(*syscall.Stat_t).Nlink != 1 || st.Size() < 1 || st.Size() > 16<<20 {
		return nil, badRead
	}
	b, e := io.ReadAll(io.LimitReader(f, st.Size()+1))
	if e != nil || int64(len(b)) != st.Size() {
		return nil, badRead
	}
	return b, nil
}
func switchInputs(paths []string) ([][]byte, error) {
	out := make([][]byte, len(paths))
	for i, p := range paths {
		v, e := readSwitchPath(p)
		if e != nil {
			return nil, e
		}
		out[i] = v
	}
	return out, nil
}
func switchCheck(marker []byte) error {
	raw, e := switchInputs([]string{rootPath + "/" + statePath, rootPath + "/pins/cycle-pins.json", rootPath + "/admission/snapshot.ready.json", rootPath + "/admission/snapshot.json"})
	if e != nil {
		return e
	}
	if marker != nil && !bytes.Equal(raw[2], marker) {
		return badRead
	}
	return validateSwitchState(raw[0], raw[1], raw[2], raw[3])
}
func withSwitchLocks(dir string, fn func() error) error {
	for _, n := range []string{".observation-cycle.lock", ".snapshot.lock"} {
		path := dir + "/" + n
		if real, e := filepath.EvalSymlinks(path); e != nil || real != path {
			return badRead
		}
		f, e := os.OpenFile(path, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
		if e != nil {
			return badRead
		}
		defer f.Close()
		st, e := f.Stat()
		if e != nil || !st.Mode().IsRegular() || st.Sys().(*syscall.Stat_t).Nlink != 1 {
			return badRead
		}
		if e = syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); e != nil {
			return e
		}
	}
	return fn()
}
func nextInputs(old [][]byte, files map[string][]byte) ([][]byte, string, error) {
	if len(old) != len(switchRel) || len(files) != 9 {
		return nil, "", badRead
	}
	var prev, next struct {
		ID string `json:"checkpoint_id"`
	}
	if json.Unmarshal(old[7], &prev) != nil || json.Unmarshal(files["backup"], &next) != nil || !cpName.MatchString(prev.ID) || !cpName.MatchString(next.ID) || prev.ID == next.ID {
		return nil, "", badRead
	}
	line := func(cp string) []byte { return []byte("STORAGE_ISSUER_ARCHIVE=" + archive + "/observer-" + cp) }
	env := old[10]
	if bytes.Count(env, []byte("STORAGE_ISSUER_ARCHIVE=")) != 1 {
		return nil, "", badRead
	}
	found := false
	for _, l := range bytes.Split(env, []byte("\n")) {
		if bytes.Equal(bytes.TrimSuffix(l, []byte("\r")), line(prev.ID)) {
			found = true
		}
	}
	if !found {
		return nil, "", badRead
	}
	out := make([][]byte, len(old))
	for i, k := range switchKeys {
		if k == "" {
			out[i] = bytes.Replace(env, line(prev.ID), line(next.ID), 1)
		} else {
			out[i] = files[k]
		}
		if len(out[i]) == 0 {
			return nil, "", badRead
		}
	}
	return out, next.ID, nil
}
func switchCommand(path, pin string, argv []string, body []byte) ([]byte, error) {
	raw, e := readSwitchPath(path)
	st, err := os.Lstat(path)
	if e != nil || err != nil || st.Sys().(*syscall.Stat_t).Uid != 0 || st.Mode().Perm()&0022 != 0 || sum(raw) != pin {
		return nil, badRead
	}
	ctx, cancel := context.WithTimeout(context.Background(), 45*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, argv[0], argv[1:]...)
	cmd.Stdin = bytes.NewReader(body)
	return cmd.Output()
}
func prepareSwitch(old [][]byte) ([][]byte, string, error) {
	dest := jobs + "/job-" + sum(old[9]) + "/signed-next"
	st, e := os.Lstat(dest)
	if errors.Is(e, os.ErrNotExist) {
		return nil, "", nil
	}
	if e != nil || !st.IsDir() || st.Mode().Perm()&0077 != 0 || st.Sys().(*syscall.Stat_t).Uid != 0 {
		return nil, "", badRead
	}
	files := map[string][]byte{}
	for k := range currentPaths {
		b, e := readSwitchPath(dest + "/" + k + ".json")
		if e != nil || len(b) > 32768 {
			return nil, "", badRead
		}
		files[k] = b
	}
	body, e := json.Marshal(files)
	if e != nil {
		return nil, "", badRead
	}
	const receiver = "/usr/local/libexec/news113-receive-afbb9707"
	ack, e := switchCommand(receiver, "afbb97077d4c6585c1c6d470331925b61a8ac685711870826ab4b3a76987b266", []string{receiver, "receive"}, body)
	var reply map[string]string
	if e != nil || json.Unmarshal(ack, &reply) != nil || len(reply) != 2 || reply["state"] != "staged" || reply["digest"] != sum(files["cycle-pins"]) {
		return nil, "", errors.New("NEWS_SWITCH_RECEIVER_REFUSED")
	}
	const copyPath = "/usr/local/libexec/news113-checkpoint-copy"
	ack, e = switchCommand(copyPath, "d98a0803cee60d9f3f0bc7d23666eec75569ce72fd614bdc59e1516b8284ec6c", []string{"/usr/bin/python3", "-I", "-B", copyPath, "next"}, nil)
	if e != nil || !bytes.HasPrefix(ack, []byte("OBSERVER_COPY_READY ")) {
		return nil, "", errors.New("NEWS_SWITCH_COPY_REFUSED")
	}
	return nextInputs(old, files)
}
func switchLive(probe bool) error {
	if !mountOK(filepath.Dir(rootPath), "") {
		return badRead
	}
	for _, dir := range []string{jobs, switchArea} {
		real, e := filepath.EvalSymlinks(dir)
		st, err := os.Lstat(dir)
		if e != nil || real != dir || err != nil || !st.IsDir() || st.Sys().(*syscall.Stat_t).Uid != 0 || st.Mode().Perm()&0077 != 0 {
			return badRead
		}
	}
	paths := make([]string, len(switchRel))
	for i, n := range switchRel {
		paths[i] = rootPath + "/" + n
	}
	const pending = switchArea + "/pending-switch"
	const admission = rootPath + "/admission"
	if _, e := os.Lstat(pending); !errors.Is(e, os.ErrNotExist) {
		if e != nil || probe {
			return badRead
		}
		return withSwitchLocks(admission, func() error {
			ok, e := recoverSwitch(switchArea, paths)
			if e != nil || !ok {
				return badRead
			}
			if e = switchCheck(nil); e != nil {
				return e
			}
			fmt.Println("INTERRUPTED_SWITCH_RESTORED")
			return nil
		})
	}
	marker, e := readSwitchPath(admission + "/snapshot.ready.json")
	if e != nil {
		return e
	}
	old, e := switchInputs(paths)
	if e != nil {
		return e
	}
	if probe {
		dir, err := switchDir(switchArea, true)
		if err != nil {
			return err
		}
		defer dir.Close()
		if err = journalCheck(paths, old); err != nil {
			return err
		}
		return switchCheck(marker)
	}
	next, cp, e := prepareSwitch(old)
	if e == nil && next == nil {
		return nil
	}
	if e == nil {
		e = withSwitchLocks(admission, func() error {
			if err := switchCheck(marker); err != nil {
				return err
			}
			if err := installSwitch(switchArea, paths, old, next); err != nil {
				if _, r := recoverSwitch(switchArea, paths); r != nil {
					return r
				}
				return err
			}
			fmt.Println("SWITCHED_INPUTS", cp, sum(next[11]))
			return nil
		})
	}
	if e == nil {
		return nil
	}
	fmt.Fprintln(os.Stderr, "STORAGE_SWITCH_ERROR", e)
	if _, err := os.Lstat(pending); !errors.Is(err, os.ErrNotExist) {
		return badRead
	}
	actual, err := switchInputs(paths)
	if err != nil {
		return err
	}
	for i, b := range actual {
		if !bytes.Equal(b, old[i]) {
			return badRead
		}
	}
	return switchCheck(nil)
}
