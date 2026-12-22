package main

import (
	"encoding/json"
	"fmt"
	"os"
	"strings"
	"testing"
)

func TestPinnedArguments(t *testing.T) {
	digest := strings.Repeat("a", 64)
	args := []string{"--config", configPath, "--policy-sha256", digest, "--collector-config-sha256", digest, "--image-digest", "sha256:" + digest, "--nonce", digest}
	if !arguments(args) {
		t.Fatal("valid arguments")
	}
	for i := range args {
		bad := append([]string{}, args...)
		bad[i] = "wrong"
		if arguments(bad) {
			t.Fatal(i)
		}
	}
	if arguments(append(args, "--nonce", digest)) {
		t.Fatal("duplicates")
	}
	var config row
	if json.Unmarshal([]byte(fmt.Sprintf(configTemplate, digest)), &config) != nil || config["helper_sha256"] != digest {
		t.Fatal("config template")
	}
}
func TestScope(t *testing.T) {
	raw := `{"schema":"storage-policy-v4","instance_id":"news-ru-production-vm113","profile":"news","volumes":[{"volume_id":"vm-root","mount_path":"/"},{"volume_id":"docker-data","mount_path":"/srv/editorial-containers"},{"volume_id":"news-project","mount_path":"/srv/max-postiz-e1"}]}`
	if !scope([]byte(raw)) {
		t.Fatal("valid scope")
	}
	for _, s := range []string{"news-project", "news-ru-production-vm113", "storage-policy-v4", "/srv/editorial-containers"} {
		if scope([]byte(strings.ReplaceAll(raw, s, "other"))) {
			t.Fatal(s)
		}
	}
}
func TestMeasuredMountIdentity(t *testing.T) {
	root, err := os.Open("/")
	if err != nil {
		t.Fatal(err)
	}
	defer root.Close()
	fd := int(root.Fd())
	id, err := mountID(fd)
	if err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile("/proc/self/mountinfo")
	if err != nil {
		t.Fatal(err)
	}
	for _, line := range strings.Split(string(data), "\n") {
		fields := strings.Fields(line)
		if len(fields) < 7 || fields[0] != id {
			continue
		}
		v := volume{"/", fields[2]}
		if err := checkMeasuredMount(fd, v, row{"mount_id": id}); err != nil {
			t.Fatal(err)
		}
		for _, prior := range []row{{}, {"mount_id": id + "0"}} {
			if err := checkMeasuredMount(fd, v, prior); err == nil || err.Error() != "STORAGE_HOST_MOUNT_IDENTITY_MISMATCH" {
				t.Fatal("accepted inconsistent measurement", prior, err)
			}
		}
		return
	}
	t.Fatal("root mount missing")
}

func TestBadMount(t *testing.T) {
	if _, err := measure(volume{"/", "99:999"}); err == nil {
		t.Fatal("wrong device")
	}
	if _, err := measure(volume{t.TempDir(), "8:1"}); err == nil {
		t.Fatal("missing mount")
	}
}

func TestInternalDockerMountsAreInventoryOnly(t *testing.T) {
	root := docker.path + "/docker"
	overlay := "90 22 0:60 / " + root + "/overlay2/test/merged rw - overlay overlay rw\n"
	shm := "91 22 0:61 / " + root + "/containers/test/mounts/shm rw - tmpfs shm rw\n"
	excluded, err := inventoryExclusions(root, []byte(overlay))
	if err != nil || len(excluded) != 1 || !excluded["/overlay2/test/merged"] {
		t.Fatal(excluded, err)
	}
	if _, err := inventoryExclusions(root, []byte(overlay+shm)); err == nil {
		t.Fatal("unexpected mount must still invalidate the inventory")
	}
	fast, err := volumeOnlyExclusions()
	if err != nil || fast["excluded_count"] != 0 || fast["excluded_digest"] != hash([]byte("[]")) {
		t.Fatal(fast, err)
	}
}
