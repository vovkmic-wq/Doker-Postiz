package main

import (
	"encoding/json"
	"fmt"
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
func TestBadMount(t *testing.T) {
	if _, err := measure(volume{"/", "99:999"}); err == nil {
		t.Fatal("wrong device")
	}
	if _, err := measure(volume{t.TempDir(), "8:1"}); err == nil {
		t.Fatal("missing mount")
	}
}
