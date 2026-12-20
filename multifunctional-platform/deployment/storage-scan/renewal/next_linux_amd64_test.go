package renewal

import (
	"encoding/base64"
	"testing"
)

func TestNextCheckpointSelection(t *testing.T) {
	cp := "news-vm113-5117c74e200f"
	if id, e := NextCheckpoint(canonical(document{"state": "waiting", "sequence": 20}), digest(nil)); e != nil || id != "" {
		t.Fatal("waiting", id, e)
	}
	for _, mode := range []string{"ready", "path", "pin", "bad_policy", "missing", "malformed", "unknown_state"} {
		t.Run(mode, func(t *testing.T) {
			id := cp
			if mode == "path" {
				id = "../" + id
			}
			docs, hashes := document{}, document{}
			for _, name := range required {
				raw := canonical(document{"checkpoint_id": id, "name": name})
				docs[name] = base64.StdEncoding.EncodeToString(raw)
				hashes[name] = digest(raw)
			}
			policy := hashes["policy"].(string)
			state := "ready"
			switch mode {
			case "pin":
				hashes["capture"] = digest(nil)
			case "bad_policy":
				policy = digest(nil)
			case "missing":
				delete(docs, "restore")
			case "malformed":
				docs["backup"] = "!"
			case "unknown_state":
				state = "unknown"
			}
			got, err := NextCheckpoint(canonical(document{"state": state, "sequence": 20, "previous": digest(nil), "documents": docs, "sha256": hashes}), policy)
			if mode == "ready" {
				if err != nil || got != cp {
					t.Fatal("ready", got, err)
				}
			} else if err == nil || got != "" {
				t.Fatal("accepted", mode)
			}
		})
	}
}
