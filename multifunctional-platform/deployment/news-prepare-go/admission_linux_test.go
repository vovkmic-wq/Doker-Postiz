package prepare

import (
	"context"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
	"os"
	"testing"
)

func TestPolicyRetentionNull(t *testing.T) {
	dir := t.TempDir()
	f, e := os.Open(dir)
	if e != nil {
		t.Fatal(e)
	}
	defer f.Close()
	for _, tc := range []struct {
		body  string
		valid bool
	}{
		{`{"data_classes":[{"archive_after_days":null,"archive_retention_days":null,"hot_retention_days":null}]}`, true},
		{`{"mandate":{"rules":{"data_classes":[{"archive_after_days":null}]}}}`, true},
		{`{"data_classes":[{"archive_after_days":null,"archive_after_days":2}]}`, false},
		{`{"data_classes":[{"other":null}]}`, false},
		{`{"mandate.rules.data_classes":[{"archive_after_days":null}]}`, false},
		{`{"archive_after_days":null}`, false},
	} {
		if uniqueJSON([]byte(tc.body)) {
			t.Fatal("model accepted null")
		}
		for _, name := range []string{"policy.json", "snapshot.json"} {
			if e = os.WriteFile(dir+"/"+name, []byte(tc.body), 0600); e != nil {
				t.Fatal(e)
			}
			_, e = readAt(int(f.Fd()), name)
			if (e == nil) != (name == "policy.json" && tc.valid) {
				t.Fatalf("%s %s: %v", name, tc.body, e)
			}
		}
	}
}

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
