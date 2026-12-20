package main

import (
	"crypto/ed25519"
	"crypto/x509"
	"encoding/base64"
	"encoding/pem"
	"errors"
	"math"
	"syscall"
	"testing"
	"time"
)

func TestCaptureResources(t *testing.T) {
	pub, sk, e := ed25519.GenerateKey(nil)
	if e != nil {
		t.Fatal(e)
	}
	der, e := x509.MarshalPKIXPublicKey(pub)
	if e != nil {
		t.Fatal(e)
	}
	keyBytes := pem.EncodeToMemory(&pem.Block{Type: "PUBLIC KEY", Bytes: der})
	sign := func(d document, id string) {
		d["signature"] = document{"algorithm": "Ed25519", "key_id": id, "value": base64.StdEncoding.EncodeToString(ed25519.Sign(sk, canonical(d)))}
	}
	const uuid = "12345678-0000-0000-0000-123456789abc"
	expected := map[string]string{"/": "1bfefdfb-34c9-46c7-854f-399d0a1dea04", "/srv/editorial-containers": "42256e95-6f80-4e38-ba0d-1ff8afda01b9", "/srv/max-postiz-e1": "53669360-37ee-4259-a109-287c190cb355", archive: uuid}
	for _, mode := range []string{"valid", "policy-pin", "key-pin", "signature", "mandate", "scope", "authority", "missing", "path", "archive-id", "uuid", "overflow", "mount", "readonly", "bytes", "archive-bytes", "inode", "stale"} {
		t.Run(mode, func(t *testing.T) {
			var volumes []document
			for i, path := range []string{"/", "/srv/editorial-containers", "/srv/max-postiz-e1", archive} {
				id := []string{"root", "container", "data", "checkpoint-archive"}[i]
				volumes = append(volumes, document{"mount_path": path, "volume_id": id, "soft_free_bytes": 4095, "soft_free_inodes": 100})
			}
			r := document{"publication_authority": false, "archive_uuid": uuid, "volumes": volumes}
			m := document{"instance_id": captureInstance, "rules": r}
			d := document{"instance_id": captureInstance, "mandate": m}
			switch mode {
			case "scope":
				m["instance_id"] = "other"
			case "authority":
				r["publication_authority"] = true
			case "missing":
				r["volumes"] = volumes[:3]
			case "path":
				volumes[1]["mount_path"] = "/"
			case "archive-id":
				volumes[3]["volume_id"] = "other"
			case "uuid":
				r["archive_uuid"] = "../other"
			case "overflow":
				volumes[0]["soft_free_bytes"] = int64(math.MaxInt64)
			case "bytes":
				volumes[0]["soft_free_bytes"] = 4096
			case "archive-bytes":
				volumes[3]["soft_free_bytes"] = 4096
			}
			sign(m, "news-storage-owner")
			if mode == "mandate" {
				m["tampered"] = true
			}
			sign(d, "vm113-news-ru-storage-policy")
			if mode == "signature" {
				d["tampered"] = true
			}
			raw := canonical(d)
			ph, kh := sum(raw), sum(keyBytes)
			deadline := time.Now().Add(5 * time.Second)
			switch mode {
			case "policy-pin":
				ph = kh
			case "key-pin":
				kh = ph
			case "stale":
				deadline = time.Now()
			}
			seen := map[string]bool{}
			e := checkCaptureResources(raw, keyBytes, ph, kh, deadline, func(path, id string) (syscall.Statfs_t, error) {
				if seen[path] || expected[path] != id {
					t.Fatal("mount scope")
				}
				seen[path] = true
				st := syscall.Statfs_t{Blocks: 1 << 22, Frsize: 4096, Bfree: 1 << 21, Bavail: (512<<20)/4096 + 1, Files: 4096, Ffree: 1101}
				if path == archive {
					st.Bavail = (1536<<20)/4096 + 1
				}
				switch mode {
				case "mount":
					return st, captureMountError
				case "readonly":
					st.Flags = 1
				case "inode":
					st.Ffree = 1100
				}
				return st, nil
			})
			if (e == nil) != (mode == "valid") || mode == "valid" && len(seen) != 4 || mode == "stale" && !errors.Is(e, captureExpired) {
				t.Fatal(mode, e)
			}
		})
	}
}
