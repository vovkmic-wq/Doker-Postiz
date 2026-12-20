package renewal

import (
	"bytes"
	"encoding/json"
	"errors"
	"regexp"
)

type LiveWriter struct{ Project, Service, ID, Image, Network string }
type LiveEngine struct{ Image, Admin string }
type VMHost struct {
	Boot            string
	Directory, Lock [2]uint64
}

var bootID = regexp.MustCompile("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
var badBinding = errors.New("VM_WRITER_BINDING_INVALID")

func VMBaseline(raw []byte) ([]byte, error) {
	if digest(raw) != "33638f929f4a0099f6df7bf0491e8b8c682aa5d5a1ffca2338ff4165d8996f24" {
		return nil, badBinding
	}
	var b document
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	if dec.Decode(&b) != nil || digest(canonical(b["plan"])) != b["independent_plan_sha256"] {
		return nil, badBinding
	}
	return canonical(b), nil
}

func writerKey(group, writer document) [2]string {
	p, _ := group["project"].(string)
	s, _ := writer["service"].(string)
	return [2]string{p, s}
}
func WriterKeys(baseline []byte) ([][2]string, error) {
	var keys [][2]string
	seen := map[[2]string]bool{}
	for _, g := range list(decode(baseline)["independent_writer_roster"]) {
		for _, r := range list(object(g)["writers"]) {
			k := writerKey(object(g), object(r))
			if k[0] == "" || k[1] == "" || seen[k] {
				return nil, badBinding
			}
			seen[k] = true
			keys = append(keys, k)
		}
	}
	if len(keys) != 7 {
		return nil, badBinding
	}
	return keys, nil
}

func approvedImage(service string, original any) any {
	switch service {
	case "profile-api":
		return "sha256:6c74dae9f1faed6b1c0a5cadbf44ef6970c82c79a11325e6854eea257b4e622a"
	case "news-prepare":
		return "sha256:9d59a4c009f11f296af623623273cee402646ea200f1a3e62d6c125563161728"
	case "news-poll-worker":
		return "sha256:3a4d3daa8db5ec4860807be7c1a3e66d32e24b0db92c80ff21f82a6f6c4b2449"
	case "news-poll-admission-issuer":
		return "sha256:4a305a1aa606a5bb48315f87efc9fe68e41069eedcd3e03ea1406055d4a8a5de"
	}
	return original
}

func BindCapture(baseline []byte, live []LiveWriter, host VMHost, cp, policy string, rev int64) ([]byte, error) {
	b := decode(baseline)
	plan := object(b["plan"])
	old, _ := plan["checkpoint_id"].(string)
	if !checkpointName.MatchString(cp) || !checkpointName.MatchString(old) || cp == old || !shaPattern.MatchString(policy) || rev <= 0 || !bootID.MatchString(host.Boot) || host.Directory[0] == 0 || host.Directory[0] != host.Lock[0] || host.Directory[1] == 0 || host.Lock[1] == 0 || host.Directory == host.Lock || b["independent_plan_sha256"] != digest(canonical(plan)) || len(live) != 7 {
		return nil, badBinding
	}
	plan = decode(bytes.ReplaceAll(canonical(plan), []byte(old), []byte(cp)))
	byKey := map[[2]string]LiveWriter{}
	used := map[string]bool{}
	for _, w := range live {
		if !shaPattern.MatchString(w.ID) || used[w.ID] || w.Network == "" || len(w.Image) != 71 || w.Image[:7] != "sha256:" || !shaPattern.MatchString(w.Image[7:]) {
			return nil, badBinding
		}
		used[w.ID] = true
		byKey[[2]string{w.Project, w.Service}] = w
	}
	ids := map[string]string{}
	for _, groups := range []any{b["independent_writer_roster"], plan["projects"]} {
		seen := map[[2]string]bool{}
		for _, g := range list(groups) {
			for _, r := range list(object(g)["writers"]) {
				row := object(r)
				key := writerKey(object(g), row)
				w, ok := byKey[key]
				id, _ := row["container_id"].(string)
				if !ok || seen[key] || !shaPattern.MatchString(id) || row["network_mode"] != w.Network || approvedImage(key[1], row["image_id"]) != w.Image {
					return nil, badBinding
				}
				if prev, exists := ids[id]; exists && prev != w.ID {
					return nil, badBinding
				}
				ids[id] = w.ID
				seen[key] = true
				row["image_id"] = w.Image
				row["container_id"] = w.ID
			}
		}
		if len(seen) != 7 || len(ids) != 7 {
			return nil, badBinding
		}
	}
	for _, raw := range list(plan["components"]) {
		row := object(raw)
		id, _ := row["container_id"].(string)
		if next, ok := ids[id]; ok {
			row["container_id"] = next
		}
	}
	pin := digest(canonical(plan))
	b["plan"] = plan
	b["mode"] = "dry"
	b["second"] = true
	b["paused_activation_revision"] = rev
	b["binding"] = document{"vmid": 113, "node": "pve", "checkpoint": cp, "source_commit": b["source_commit"], "boot_id": host.Boot, "plan_sha256": pin, "admission_directory_identity": host.Directory, "observer_lock_identity": host.Lock}
	b["expected_live_policy_sha256"] = policy
	b["independent_plan_sha256"] = pin
	return canonical(b), nil
}
