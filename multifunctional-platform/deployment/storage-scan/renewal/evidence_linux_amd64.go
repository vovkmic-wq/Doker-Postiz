package renewal

import (
	"crypto/ed25519"
	"encoding/base64"
	"encoding/hex"
	"time"
)

// ReadEvidence processes the authenticated VM113 bridge response under a
// separately pinned policy. The bridge provides the current sequence; the
// caller must additionally reconcile the ledger before issuing a successor.
func ReadEvidence(raw, policy []byte, policyHash string, verifier ed25519.PublicKey, now time.Time) (Bundle, Trust, Window, error) {
	fail := func() (Bundle, Trust, Window, error) { return Bundle{}, Trust{}, Window{}, badTransfer }
	if digest(policy) != policyHash || len(verifier) != ed25519.PublicKeySize {
		return fail()
	}
	ownerText, _ := decode(policy)["owner_public_key_hex"].(string)
	owner, err := hex.DecodeString(ownerText)
	if err != nil || len(owner) != ed25519.PublicKeySize {
		return fail()
	}
	fields, err := bridge(raw)
	if err != nil || len(fields) != 4 {
		return fail()
	}
	b := Bundle{Policy: policy}
	for k, ptr := range map[string]*[]byte{"backup": &b.Backup, "restore": &b.Restore, "renewal": &b.Renewal, "cycle-pins": &b.Manifest} {
		text, _ := fields[k].(string)
		value, e := base64.StdEncoding.Strict().DecodeString(text)
		if e != nil || len(value) == 0 || base64.StdEncoding.EncodeToString(value) != text {
			return fail()
		}
		*ptr = value
	}
	t := Trust{Owner: owner, Verifier: verifier, Sequence: number(decode(b.Manifest)["sequence"]), ManifestHash: digest(b.Manifest)}
	w, e := Inspect(b, t, now)
	if e != nil {
		return Bundle{}, Trust{}, Window{}, e
	}
	return b, t, w, nil
}
