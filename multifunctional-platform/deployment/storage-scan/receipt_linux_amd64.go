package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"syscall"
	"time"
)

// Configuration is deliberately restricted to the approved VM113 layout.
const configTemplate = `{"allowed_excluded_mounts":{"allowed_fstypes":["overlay"],"descend":false,"mode":"exclude-nested","require_different_device":true},"component_id":"docker","deadline_seconds":65,"expected_device":{"major":8,"minor":16},"helper_id":"max-postiz-storage-docker-stat","helper_sha256":"%s","helper_version":"1.0.0","instance_id":"news-ru-production-vm113","max_age_seconds":180,"max_entries":2500000,"policy_path":"/etc/max-postiz/storage-observer/storage-policy.json","profile":"news","schema":"storage-host-docker-config-v3","volume_id":"docker-data"}`
const instance = "news-ru-production-vm113"
const configPath = "/etc/max-postiz/storage-observer/docker-host.json"
const policyPath = "/etc/max-postiz/storage-observer/storage-policy.json"
const exePath = "/usr/local/libexec/max-postiz-storage-docker-stat"

var digest = regexp.MustCompile("^[0-9a-f]{64}$")

func hash(data []byte) string { return fmt.Sprintf("%x", sha256.Sum256(data)) }
func trusted(path string, limit int64) ([]byte, error) {
	parent, e := openDir(filepath.Dir(path))
	if e != nil {
		return nil, e
	}
	defer syscall.Close(parent)
	fd, e := syscall.Openat(parent, filepath.Base(path), syscall.O_CLOEXEC|syscall.O_NOFOLLOW|syscall.O_NONBLOCK|syscall.O_RDONLY, 0)
	if e != nil {
		return nil, e
	}
	f := os.NewFile(uintptr(fd), path)
	defer f.Close()
	var a, b syscall.Stat_t
	if syscall.Fstat(fd, &a) != nil || a.Mode&syscall.S_IFMT != syscall.S_IFREG || a.Mode&022 != 0 || a.Uid != 0 || a.Size > limit {
		return nil, errors.New("STORAGE_HOST_INPUT_INVALID")
	}
	body, e := io.ReadAll(io.LimitReader(f, limit+1))
	if e != nil || int64(len(body)) != a.Size || syscall.Fstat(fd, &b) != nil || a.Ctim != b.Ctim || a.Mtim != b.Mtim {
		return nil, errors.New("STORAGE_HOST_INPUT_CHANGED")
	}
	return body, nil
}
func scope(policy []byte) bool {
	var p struct {
		Schema, Profile string
		Instance        string `json:"instance_id"`
		Volumes         []struct {
			ID   string `json:"volume_id"`
			Path string `json:"mount_path"`
		}
	}
	if json.Unmarshal(policy, &p) != nil || p.Schema != "storage-policy-v4" || p.Instance != instance || p.Profile != "news" {
		return false
	}
	ids := map[string]string{}
	paths := map[string]bool{}
	for _, v := range p.Volumes {
		if v.ID == "" || !strings.HasPrefix(v.Path, "/") || ids[v.ID] != "" || paths[v.Path] {
			return false
		}
		ids[v.ID] = v.Path
		paths[v.Path] = true
	}
	return ids["docker-data"] == docker.path && ids["vm-root"] == "/" && ids["news-project"] == "/srv/max-postiz-e1"
}
func arguments(args []string) bool {
	return len(args) == 10 && args[0] == "--config" && args[1] == configPath && args[2] == "--policy-sha256" && digest.MatchString(args[3]) && args[4] == "--collector-config-sha256" && digest.MatchString(args[5]) && args[6] == "--image-digest" && strings.HasPrefix(args[7], "sha256:") && digest.MatchString(args[7][7:]) && args[8] == "--nonce" && digest.MatchString(args[9])
}
func receipt(args []string) ([]byte, error) {
	if !arguments(args) {
		return nil, errors.New("STORAGE_HOST_INPUT_DIGEST_INVALID")
	}
	cfg, e := trusted(configPath, 1<<20)
	if e != nil {
		return nil, e
	}
	exe, e := trusted(exePath, 16<<20)
	if e != nil {
		return nil, e
	}
	if !bytes.Equal(cfg, []byte(fmt.Sprintf(configTemplate, hash(exe)))) {
		return nil, errors.New("STORAGE_HOST_HELPER_HASH_MISMATCH")
	}
	policy, e := trusted(policyPath, 1<<20)
	if e != nil {
		return nil, e
	}
	if hash(policy) != args[3] || !scope(policy) {
		return nil, errors.New("STORAGE_HOST_POLICY_SCOPE_MISMATCH")
	}
	return sample(cfg, args)
}

func nestedMounts() (row, error) {
	raw, e := os.ReadFile("/proc/self/mountinfo")
	if e != nil {
		return nil, e
	}
	records := []row{}
	for _, l := range strings.Split(string(raw), "\n") {
		f := strings.Fields(l)
		if len(f) < 7 || !strings.HasPrefix(f[4], docker.path+"/docker/") {
			continue
		}
		sep := strings.Index(l, " - ")
		dev := strings.Split(f[2], ":")
		if sep < 0 || !strings.HasPrefix(l[sep:], " - overlay ") || f[2] == docker.device || len(dev) != 2 || strings.Contains(f[4], "\\") {
			return nil, errors.New("STORAGE_HOST_NESTED_MOUNT_INVALID")
		}
		major, e := strconv.Atoi(dev[0])
		if e != nil {
			return nil, e
		}
		minor, e := strconv.Atoi(dev[1])
		if e != nil {
			return nil, e
		}
		records = append(records, row{"mount_id": f[0], "major": major, "minor": minor, "fstype": "overlay", "target_path_sha256": hash([]byte(f[4]))})
	}
	sort.Slice(records, func(i, j int) bool { return records[i]["mount_id"].(string) < records[j]["mount_id"].(string) })
	data, e := json.Marshal(records)
	if e != nil {
		return nil, e
	}
	var cfg struct {
		Policy json.RawMessage `json:"allowed_excluded_mounts"`
	}
	if e = json.Unmarshal([]byte(configTemplate), &cfg); e != nil {
		return nil, e
	}
	return row{"policy_sha256": hash(cfg.Policy), "excluded_count": len(records), "excluded_digest": hash(data)}, nil
}

const pg = "/srv/max-postiz-e1/news-ru-production-vm113/instance-data/news-ru-production-vm113/postgres/"

type component struct {
	id, vol string
	paths   []string
	v       volume
}

var components = []component{
	{"postgres_database", "news-project", []string{pg + "base"}, mounts[2]},
	{"postgres_wal", "news-project", []string{pg + "pg_wal"}, mounts[2]},
	{"temporal", "docker-data", []string{docker.path + "/docker/volumes/news-ru-vm113-postiz_postiz-db-data/_data/base/17775"}, docker},
	{"temporary", "vm-root", []string{"/tmp", "/var/tmp"}, mounts[0]},
}

func scanComponent(path string, v volume, b *budget, visited seen) (metrics, error) {
	fd, e := openDir(path)
	if e != nil {
		return metrics{}, e
	}
	defer syscall.Close(fd)
	if _, e = check(fd, v); e != nil {
		return metrics{}, errors.New("STORAGE_HOST_MOUNT_IDENTITY_MISMATCH")
	}
	m, e := scan(fd, b, visited, nil)
	if e != nil {
		if errors.Is(e, syscall.ENOENT) || e.Error() == "scan changed" {
			return metrics{}, errors.New("STORAGE_HOST_SCAN_CHANGED")
		}
		return metrics{}, e
	}
	return m, same(fd, path, v)
}
func sample(cfg []byte, args []string) ([]byte, error) {
	start := time.Now()
	b := &budget{2500000, start.Add(65 * time.Second)}
	volumeRow, e := measure(docker)
	if e != nil {
		return nil, e
	}
	nested, e := nestedMounts()
	if e != nil {
		return nil, e
	}
	dockerFD, e := openDir(docker.path + "/docker")
	if e != nil {
		return nil, e
	}
	defer syscall.Close(dockerFD)
	if _, e = check(dockerFD, docker); e != nil {
		return nil, e
	}
	stats := row{"allocated_bytes": volumeRow["allocated_bytes"], "allocated_inodes": volumeRow["allocated_inodes"], "entries_scanned": 0, "elapsed_ms": time.Since(start).Milliseconds(), "complete": true}
	rows := []row{}
	for _, comp := range components {
		visited := seen{}
		var size uint64
		for _, path := range comp.paths {
			m, e := scanComponent(path, comp.v, b, visited)
			if e != nil {
				return nil, e
			}
			size += m.Bytes
		}
		rows = append(rows, row{"component_id": comp.id, "volume_id": comp.vol, "path": comp.paths[0], "state": "measured", "bytes": size, "inodes": len(visited)})
	}
	if e = same(dockerFD, docker.path+"/docker", docker); e != nil {
		return nil, e
	}
	if time.Now().After(b.deadline) {
		return nil, errors.New("STORAGE_HOST_SCAN_DEADLINE")
	}
	stamp := start.UTC().Truncate(time.Second)
	return json.Marshal(row{"schema": "storage-host-docker-receipt-v3", "instance_id": instance, "profile": "news", "helper_config_sha256": hash(cfg), "policy_sha256": args[3], "collector_config_sha256": args[5], "image_digest": args[7], "nonce": args[9], "observed_at": stamp.Format(time.RFC3339), "expires_at": stamp.Add(180 * time.Second).Format(time.RFC3339), "component_id": "docker", "volume_id": "docker-data", "path": docker.path, "device": row{"major": 8, "minor": 16, "mount_id": volumeRow["mount_id"], "mount_root": "/"}, "metrics": stats, "nested_mounts": nested, "components": rows})
}
