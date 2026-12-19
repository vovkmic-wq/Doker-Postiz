package prepare

import (
	"context"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
	"testing"
)

func TestStorageProof(t *testing.T) {
	pub, key, e := ed25519.GenerateKey(nil)
	if e != nil {
		t.Fatal(e)
	}
	sig := base64.StdEncoding.EncodeToString(ed25519.Sign(key, []byte(`{"instance_id":"test","revision":17}`)))
	doc := map[string]any{"revision": 17, "instance_id": "test", "signature": map[string]string{"value": sig, "key_id": "trusted", "algorithm": "Ed25519"}}
	b, _ := json.Marshal(doc)
	if !signed(b, "trusted", pub) || signed(b, "other", pub) {
		t.Fatal("key binding")
	}
	doc["revision"] = 18
	b, _ = json.Marshal(doc)
	if signed(b, "trusted", pub) {
		t.Fatal("tamper")
	}
	a := Authority{Directory: t.TempDir(), PolicyKey: pub, PolicyID: "trusted"}
	if e = a.WithReceipt(context.Background(), Task{}, func(json.RawMessage) error { panic("commit") }); e != ErrAdmission {
		t.Fatal(e)
	}
}
