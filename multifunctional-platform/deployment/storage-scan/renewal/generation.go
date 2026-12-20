package renewal

import (
	"crypto/ed25519"
	"crypto/x509"
	"encoding/base64"
	"encoding/pem"
	"strings"
)

// GenerationInputs renders the two unsigned documents from independently
// verified pins. It does not open the ledger or access any private key.
func GenerationInputs(pins map[string]string, cp, head string, floor int64, restore []byte, key ed25519.PublicKey) ([]byte, []byte, error) {
	if len(pins) != len(required) || !checkpointName.MatchString(cp) || !validPin.MatchString(head) || floor < 1 || floor >= 1<<62 || len(restore) == 0 || digest(restore) != pins["restore"] || len(key) != ed25519.PublicKeySize {
		return nil, nil, errRequest
	}
	for _, k := range required {
		if !validPin.MatchString(pins[k]) {
			return nil, nil, errRequest
		}
	}
	der, err := x509.MarshalPKIXPublicKey(key)
	if err != nil {
		return nil, nil, err
	}
	pub := pem.EncodeToMemory(&pem.Block{Type: "PUBLIC KEY", Bytes: der})
	scope := document{"instance_id": instance, "profile": "news", "checkpoint_id": cp, "fence_id": "fence-" + cp, "deployment_sha256": pins["deployment"]}
	lock := document{"schema": "news-rss-recovery-owner-lock-v1", "state": "candidate", "operation": "new_collection", "publication_authority": false, "source_sequence": floor, "restored_sequence": floor + 1, "authority_public_key_sha256": digest(key), "expected_ledger_head_sha256": head, "capture_evidence_sha256": pins["capture"]}
	for k, v := range scope {
		lock[k] = v
	}
	for _, k := range []string{"policy", "capture_plan", "backup", "restore", "source_runtime", "restored_runtime"} {
		lock[k+"_sha256"] = pins[k]
	}
	lb := canonical(lock)
	scope["owner_lock_sha256"] = digest(lb)
	receipt := func(role string, seq int64, hash any) document {
		d := document{"schema": "storage-owner-generation-receipt-v1", "source_receipt_sha256": nil, "restore_receipt_sha256": hash, "role": role, "sequence": seq, "runtime_sha256": pins[role+"_runtime"]}
		for k, v := range scope {
			d[k] = v
		}
		return d
	}
	r := document{"schema": "storage-owner-generation-issue-request-v1", "request_id": "vm113-news-" + strings.TrimPrefix(cp, "news-vm113-") + "-ownerpair-v1",
		"authority_key_id": "vm113-owner-generation-v1", "authority_public_key_sha256": digest(key), "authority_public_key_pem_b64": base64.StdEncoding.EncodeToString(pub),
		"restore_receipt_b64": base64.StdEncoding.EncodeToString(restore), "expected_ledger_head_sha256": head, "sequence_floor": floor,
		"expected_source_runtime_sha256": pins["source_runtime"], "expected_restored_runtime_sha256": pins["restored_runtime"],
		"source_payload": receipt("source", floor, nil), "restored_payload_template": receipt("restored", floor+1, pins["restore"])}
	for k, v := range scope {
		r["expected_"+k] = v
	}
	return lb, canonical(r), nil
}
