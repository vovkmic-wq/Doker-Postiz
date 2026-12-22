package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"news113/storage-scan/renewal"
	"os"
	"strings"
	"syscall"
	"time"
)

func bindingHost() (renewal.VMHost, error) {
	var h renewal.VMHost
	boot, e := os.ReadFile("/proc/sys/kernel/random/boot_id")
	if e != nil {
		return h, e
	}
	h.Boot = strings.TrimSpace(string(boot))
	a, e := switchDir(rootPath+"/admission", false)
	if e != nil {
		return h, e
	}
	defer a.Close()
	var dir, lock syscall.Stat_t
	fd, e := syscall.Openat(int(a.Fd()), ".observation-cycle.lock", switchFlags|syscall.O_RDONLY, 0)
	if e != nil {
		return h, e
	}
	defer syscall.Close(fd)
	if syscall.Fstat(int(a.Fd()), &dir) != nil || syscall.Fstat(fd, &lock) != nil || lock.Mode&syscall.S_IFMT != syscall.S_IFREG || lock.Nlink != 1 || lock.Mode&07777 != 0600 || lock.Uid != 10001 {
		return h, badRead
	}
	h.Directory = [2]uint64{dir.Dev, dir.Ino}
	h.Lock = [2]uint64{lock.Dev, lock.Ino}
	return h, nil
}
func livePackage(cp string, revision int64, dry []byte, preview bool) ([]byte, []byte, error) {
	return checkedPackage(cp, revision, dry, preview, false)
}

func checkedPackage(cp string, revision int64, dry []byte, preview, compare bool) ([]byte, []byte, error) {
	if e := checkpointScope(jobs, checkpointHash); e != nil {
		return nil, nil, e
	}
	raw, e := readSwitchPath(jobs + "/baseline.json")
	if e != nil {
		return nil, nil, e
	}
	base, e := renewal.VMBaseline(raw)
	if e != nil {
		return nil, nil, e
	}
	keys, e := renewal.WriterKeys(base)
	if e != nil {
		return nil, nil, e
	}
	ids, e := renewal.EngineIDs(base)
	if e != nil {
		return nil, nil, e
	}
	writers, engines, e := dockerBindings(checkpointRun, keys, ids)
	if e != nil {
		return nil, nil, e
	}
	targets, e := renewal.EngineBundle(base, engines)
	if e != nil {
		return nil, nil, e
	}
	host, e := bindingHost()
	if e != nil {
		return nil, nil, e
	}
	bound, e := renewal.BindCapture(base, writers, host, cp, policySHA, revision)
	if e != nil {
		return nil, nil, e
	}
	guest, e := readSwitchPath(jobs + "/capture-guest.local.py")
	if e != nil {
		return nil, nil, e
	}
	if dry == nil {
		var hold map[string]json.Token
		if preview {
			hold, e = readCaptureHold(checkpointRun, false)
		} else {
			hold, e = pausedCaptureHold(checkpointRun, revision, false)
		}
		if e != nil {
			return nil, nil, e
		}
		uuid, err := archiveIdentity()
		if err != nil {
			return nil, nil, err
		}
		if err = captureResources(); err != nil {
			return nil, nil, err
		}
		ctx, cancel := context.WithTimeout(context.Background(), 45*time.Second)
		defer cancel()
		dry, err = renewal.NativeDry(ctx, bound, guest, uuid, hold)
		if err != nil {
			return nil, nil, err
		}
		if preview {
			if compare {
				input, err := renewal.DryRequest(bound, guest, true)
				if err != nil {
					return nil, nil, err
				}
				output, err := dryEngine(input)
				if err != nil {
					return nil, nil, err
				}
				previous, err := renewal.DryReport(output)
				if err != nil {
					return nil, nil, err
				}
				if err = dryMismatch(previous, dry); err != nil {
					return nil, nil, err
				}
			}
			return nil, dry, nil
		}
	} else if preview {
		return nil, nil, badRead
	}
	mods := map[string][]byte{}
	for _, name := range []string{"check_e3_search_restore.py", "checkpoint_docker_binding.py", "checkpoint_postgres_artifact.py", "news_checkpoint_restore.py", "volume_checkpoint.py"} {
		b, e := readSwitchPath(jobs + "/" + name)
		if e != nil {
			return nil, nil, e
		}
		mods[name] = b
	}
	return renewal.CapturePackage(bound, targets, guest, dry, mods)
}
func bindingCheck() error {
	root, e := os.OpenRoot(rootPath)
	if e != nil {
		return e
	}
	defer root.Close()
	r, old, e := loadReceiver(root)
	if e != nil {
		return e
	}
	cp, _ := switchObject(r.Previous.Backup)["checkpoint_id"].(string)
	prev, _ := switchObject(old["context"])["previous_renewal_sha256"].(string)
	if !cpName.MatchString(cp) || !observerDigest.MatchString(prev) || sum(r.Previous.Policy) != policySHA {
		return badRead
	}
	raw, e := switchInputs([]string{jobs + "/" + cp + "/package.json", jobs + "/job-" + prev + "/pending.json"})
	if e != nil {
		return e
	}
	dry, rev, e := renewal.RecordedDry(raw[0])
	if e != nil {
		return e
	}
	pkg, ev, e := livePackage(cp, rev, dry, false)
	if e != nil {
		return e
	}
	if !bytes.Equal(pkg, raw[0]) || !bytes.Equal(ev, raw[1]) {
		return badRead
	}
	_, now, e := loadReceiver(root)
	if e != nil || !sameSet(now, old) {
		return badRead
	}
	fmt.Println("BINDINGS_MATCH", r.Trust.Sequence, rev, sum(pkg))
	return nil
}

// Report field names only. Consecutive probes can observe different leases.
func dryMismatch(old, current []byte) error {
	if bytes.Equal(old, current) {
		return nil
	}
	var a, b map[string]json.RawMessage
	if json.Unmarshal(old, &a) == nil && json.Unmarshal(current, &b) == nil {
		for _, key := range []string{"hold", "writer_states", "archive_uuid", "plan_sha", "storage", "writers", "components", "mode", "capture_performed"} {
			if bytes.Equal(a[key], b[key]) {
				continue
			}
			if key == "hold" {
				left, right := switchObject(a[key]), switchObject(b[key])
				for _, k := range []string{"polling_rev", "active_sources", "active_claims", "mutation_leases", "ready_candidates", "open_dispatch", "paused_targets", "polling_state", "inflight_poll"} {
					if left[k] != right[k] {
						return errors.New("NATIVE_DRY_MISMATCH hold." + k)
					}
				}
			}
			return errors.New("NATIVE_DRY_MISMATCH " + key)
		}
	}
	return errors.New("NATIVE_DRY_MISMATCH")
}
