package prepare

import (
	"bytes"
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestIsolatedCluster(t *testing.T) {
	if os.Getenv("NEWS_GO_ISOLATED_CLUSTER") != "1" {
		t.Skip("requires isolated OpenCode")
	}
	data, err := os.ReadFile("/runtime/data/opencode-runtime/access.json")
	var access struct{ Password string }
	if err != nil || json.Unmarshal(data, &access) != nil || access.Password == "" {
		t.Fatal("access")
	}
	client, err := NewOpenCode("/probe", "/runtime/data/opencode-runtime", "http://127.0.0.1:4108", "opencode", access.Password, &journal{})
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Minute)
	defer cancel()
	const original = "В Петербурге 12 апреля на улице Мира открыли новую детскую библиотеку. Читателям доступны два зала."
	for _, tc := range []struct {
		id, text string
		same     bool
	}{
		{"mirror", "На улице Мира в Санкт-Петербурге 12 апреля начала работу детская библиотека с двумя залами.", true},
		{"different", "В Выборге 17 мая на улице Садовой открыли новую детскую библиотеку. Читателям доступны три зала.", false},
	} {
		input := canon(obj{"candidate": original, "material": tc.text})
		dir := filepath.Join("/probe", "claims")
		if err = record(dir, tc.id+".intent.json", obj{"input_sha256": sha(input)}); err != nil {
			t.Fatal(err)
		}
		var proof Completion
		raw, e := client.Generate(ctx, Writer, "cluster", input, &proof)
		if e != nil {
			t.Fatal(tc.id, e)
		}
		replay, e := client.Replay(Writer, "cluster", input, proof)
		if e != nil || !bytes.Equal(raw, replay) || proof.Text != sha(raw) {
			t.Fatal("replay", tc.id)
		}
		result := parseDoc(raw)
		if err = record(dir, tc.id+".receipt.json", obj{"native": proof, "result": result}); err != nil {
			t.Fatal(err)
		}
		if len(result) != 2 || result["same_event"] != tc.same || str(result["reason"]) == "" {
			t.Error(tc.id, "invalid cluster verdict")
		}
	}
}
