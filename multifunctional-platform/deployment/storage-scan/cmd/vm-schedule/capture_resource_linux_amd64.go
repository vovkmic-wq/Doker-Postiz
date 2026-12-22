package main

import (
	"bytes"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
	"errors"
	"os"
	"regexp"
	"syscall"
	"time"
)

const captureOwnerPin = "a25c0bc7f6ca7a38dfe0507468a7bbef80a30bc69c6f47d525b58b57fe2e8b5b"
const captureInstance = "news-ru-production-vm113"

var captureUUID = regexp.MustCompile("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
var captureMountError = errors.New("NEWS_CAPTURE_RESOURCE_MOUNT_INVALID")
var captureExpired = errors.New("NEWS_CAPTURE_RESOURCE_SAMPLE_STALE")

func captureSignature(raw []byte, owner ed25519.PublicKey, id string) bool {
	if len(owner) != ed25519.PublicKeySize || switchObject(raw)["instance_id"] != captureInstance {
		return false
	}
	var obj map[string]json.RawMessage
	if json.Unmarshal(raw, &obj) != nil {
		return false
	}
	sig := switchObject(obj["signature"])
	value, _ := sig["value"].(string)
	proof, e := base64.StdEncoding.Strict().DecodeString(value)
	if e != nil || len(sig) != 3 || sig["algorithm"] != "Ed25519" || sig["key_id"] != id || base64.StdEncoding.EncodeToString(proof) != value {
		return false
	}
	// Policy bytes are already canonical and independently pinned. Preserve
	// nested signatures and number spelling when removing just this signature.
	delete(obj, "signature")
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetEscapeHTML(false)
	return enc.Encode(obj) == nil && ed25519.Verify(owner, bytes.TrimSuffix(buf.Bytes(), []byte("\n")), proof)
}

func captureStat(path, uuid string) (syscall.Statfs_t, error) {
	var fs syscall.Statfs_t
	var dev, actual syscall.Stat_t
	if !captureUUID.MatchString(uuid) || syscall.Stat("/dev/disk/by-uuid/"+uuid, &dev) != nil || dev.Mode&syscall.S_IFMT != syscall.S_IFBLK {
		return fs, captureMountError
	}
	var d *os.File
	var e error
	if path == "/" {
		d, e = os.Open("/")
	} else {
		d, e = switchDir(path, false)
	}
	if e != nil {
		return fs, captureMountError
	}
	defer d.Close()
	fd := int(d.Fd())
	if syscall.Fstat(fd, &actual) != nil || actual.Dev != dev.Rdev {
		return fs, captureMountError
	}
	if path != "/" {
		parent, e := syscall.Openat(fd, "..", switchFlags|syscall.O_DIRECTORY, 0)
		if e != nil {
			return fs, captureMountError
		}
		defer syscall.Close(parent)
		var upper syscall.Stat_t
		if syscall.Fstat(parent, &upper) != nil || upper.Dev == actual.Dev {
			return fs, captureMountError
		}
	}
	if syscall.Fstatfs(fd, &fs) != nil {
		return fs, captureMountError
	}
	return fs, nil
}

type captureVolumeRule struct {
	Path   string `json:"mount_path"`
	ID     string `json:"volume_id"`
	Bytes  *int64 `json:"soft_free_bytes"`
	Inodes *int64 `json:"soft_free_inodes"`
}

func checkCaptureResources(raw, pem []byte, policyPin, keyPin string, deadline time.Time, stat func(string, string) (syscall.Statfs_t, error)) error {
	if sum(raw) != policyPin || sum(pem) != keyPin {
		return badRead
	}
	owner := key(pem)
	var doc struct {
		Mandate json.RawMessage `json:"mandate"`
	}
	if !captureSignature(raw, owner, "vm113-news-ru-storage-policy") || json.Unmarshal(raw, &doc) != nil || !captureSignature(doc.Mandate, owner, "news-storage-owner") {
		return badRead
	}
	var m struct {
		Rules struct {
			Authority *bool               `json:"publication_authority"`
			Archive   string              `json:"archive_uuid"`
			Volumes   []captureVolumeRule `json:"volumes"`
		} `json:"rules"`
	}
	if json.Unmarshal(doc.Mandate, &m) != nil || m.Rules.Authority == nil || *m.Rules.Authority || !captureUUID.MatchString(m.Rules.Archive) || len(m.Rules.Volumes) != 4 {
		return badRead
	}
	mounts := map[string]string{
		"/":                         "1bfefdfb-34c9-46c7-854f-399d0a1dea04",
		"/srv/editorial-containers": "42256e95-6f80-4e38-ba0d-1ff8afda01b9",
		"/srv/max-postiz-e1":        "53669360-37ee-4259-a109-287c190cb355",
		archive:                     m.Rules.Archive,
	}
	seen := map[string]bool{}
	for _, v := range m.Rules.Volumes {
		uuid := mounts[v.Path]
		if uuid == "" || v.ID == "" || seen[v.ID] || v.Bytes == nil || v.Inodes == nil || (v.Path == archive) != (v.ID == "checkpoint-archive") {
			return badRead
		}
		seen[v.ID] = true
		delete(mounts, v.Path)
		if !time.Now().Before(deadline) {
			return captureExpired
		}
		fs, e := stat(v.Path, uuid)
		if e != nil {
			return e
		}
		reserve := int64(512 << 20)
		if v.ID == "checkpoint-archive" {
			reserve = 1536 << 20
		}
		// Capture has strict floors, whereas observerCheckRoom permits equality.
		if e = observerCheckRoom(fs, *v.Bytes, *v.Inodes, reserve+1, 1001); e != nil {
			return e
		}
	}
	if !time.Now().Before(deadline) {
		return captureExpired
	}
	return nil
}

func captureResources() error {
	deadline := time.Now().Add(5 * time.Second)
	root, e := os.OpenRoot(rootPath)
	if e != nil {
		return badRead
	}
	defer root.Close()
	policy, e := readStrict(root, "admission/policy.json")
	if e != nil {
		return e
	}
	pem, e := readStrict(root, "pins-trust/policy.pub.pem")
	if e != nil {
		return e
	}
	return checkCaptureResources(policy, pem, livePolicy, captureOwnerPin, deadline, captureStat)
}
