package renewal

import (
	"bytes"
	"crypto/ed25519"
	"encoding/base64"
	"os"
)

// IssueMounted replays preparation against a fresh authenticated predecessor
// and read-only archive before invoking the ledger. It cannot sign renewals.
func (p Preparation) IssueMounted(root *os.File, inputs map[string][]byte, transfer []byte, jobPin string, boundary ed25519.PublicKey, commit func([]byte, string) ([]byte, error), seal func([]byte) ([]byte, error)) (AuthorityProof, error) {
	var zero AuthorityProof
	if len(inputs) != 13 || commit == nil || seal == nil || digest(inputs["authority-job"]) != jobPin || len(boundary) != ed25519.PublicKeySize || bytes.Equal(boundary, p.Generation) || bytes.Equal(boundary, p.Trust.Owner) || bytes.Equal(boundary, p.Trust.Verifier) {
		return zero, invalidIssue
	}
	j := decode(inputs["authority-job"])
	p.Issued = stamp(j["issued_at"])
	p.Floor = number(j["sequence_floor"])
	if p.Head != j["ledger_head"] || !validPin.MatchString(p.Head) || p.Floor < 1 || p.Issued.IsZero() {
		return zero, invalidIssue
	}
	docs := map[string][]byte{}
	for _, name := range required {
		docs[name] = inputs[name]
	}
	replay := func(msg []byte) ([]byte, error) {
		r := decode(inputs["renewal"])
		if !signed(r, p.Trust.Verifier, "news-storage-verifier") {
			return nil, invalidIssue
		}
		s, _ := object(r["signature"])["value"].(string)
		delete(r, "signature")
		if !bytes.Equal(canonical(r), msg) {
			return nil, invalidIssue
		}
		return base64.StdEncoding.Strict().DecodeString(s)
	}
	prepared, err := p.PrepareMounted(root, docs, transfer, replay)
	if err != nil {
		return zero, err
	}
	for k, raw := range prepared {
		if !bytes.Equal(inputs[k], raw) {
			return zero, invalidIssue
		}
	}
	req := prepared["request"]
	pair, err := commit(bytes.Clone(req), digest(req))
	if err != nil {
		return zero, err
	}
	prev := Transition{Current: p.Trust, RenewalSequence: number(decode(p.Previous.Manifest)["renewal_sequence"]), RenewalHash: digest(p.Previous.Renewal)}
	return SealBoundary(prepared["authority-job"], jobPin, p.Head, p.Archive, p.Floor, prev, p.Now, prepared, pair, p.Generation, boundary, seal)
}

func (proof AuthorityProof) StoreIssued(folder string) error {
	files := map[string][]byte{"owner_pair.json": proof.Pair, "boundary.json": proof.Boundary, "issuance.json": proof.Issuance}
	for _, data := range files {
		if len(data) == 0 {
			return invalidIssue
		}
	}
	return commitInputs(folder, []string{"owner_pair.json", "boundary.json", "issuance.json"}, files)
}
