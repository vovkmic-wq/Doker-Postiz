package renewal

import (
	"crypto/ed25519"
	"testing"
)

func TestLedgerPairRejectsCompositeValues(t *testing.T) {
	pub, priv, err := ed25519.GenerateKey(nil)
	if err != nil {
		t.Fatal(err)
	}
	pins := map[string]string{}
	for _, name := range required {
		pins[name] = digest([]byte(name))
	}
	_, raw, err := GenerationInputs(pins, "news-vm113-111122223333", digest(nil), 1, []byte("restore"), pub)
	if err != nil {
		t.Fatal(err)
	}
	reserved, err := Reservation(raw, digest(raw), pub)
	if err != nil {
		t.Fatal(err)
	}
	issued, err := IssuePair(raw, digest(raw), pub, func(msg []byte) ([]byte, error) { return ed25519.Sign(priv, msg), nil })
	if err != nil {
		t.Fatal(err)
	}
	for _, base := range []LedgerPair{reserved, issued} {
		if _, err := base.Verify(pub); err != nil {
			t.Fatal(err)
		}
		for kind, bad := range map[string]any{"object": document{}, "array": []any{}} {
			for _, field := range []string{"owner_lock_sha256", "fence_id", "checkpoint_id", "deployment_sha256", "source_runtime_sha256", "restored_runtime_sha256"} {
				t.Run(base.State+"/"+kind+"/"+field, func(t *testing.T) {
					p := base
					r := decode(p.Request)
					r["expected_"+field] = bad
					for _, name := range []string{"source_payload", "restored_payload_template"} {
						d := object(r[name])
						if _, ok := d[field]; ok {
							d[field] = bad
						}
						if d["role"].(string)+"_runtime_sha256" == field {
							d["runtime_sha256"] = bad
						}
					}
					p.Request = canonical(r)
					p.Input = digest(p.Request)
					if p.State == "issued" {
						pair := decode(p.Result)
						pair[field] = bad
						p.Result = canonical(pair)
						h := digest(p.Result)
						p.ResultHash = &h
					}
					if _, e := p.Verify(pub); e == nil || e.Error() != "RENEWAL_PAIR_CORRUPT" {
						t.Fatalf("expected corruption error, got %v", e)
					}
				})
			}
		}
	}
}
