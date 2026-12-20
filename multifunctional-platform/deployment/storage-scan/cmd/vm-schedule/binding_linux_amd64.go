package main

import (
	"bytes"
	"fmt"
	"news113/storage-scan/renewal"
	"os"
	"strings"
	"syscall"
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
		input, err := renewal.DryRequest(bound, guest, preview)
		if err != nil {
			return nil, nil, err
		}
		output, err := dryEngine(input)
		if err != nil {
			return nil, nil, err
		}
		dry, err = renewal.DryReport(output)
		if err != nil {
			return nil, nil, err
		}
		if preview {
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
