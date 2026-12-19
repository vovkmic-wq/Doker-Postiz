package prepare

import (
	"context"
	"encoding/hex"
	"encoding/json"
	"os"
	"testing"
	"time"
)

func TestPythonV4(t *testing.T) {
	b, e := os.ReadFile("python-v4.json")
	var data []json.RawMessage
	if e != nil || json.Unmarshal(b, &data) != nil || len(data) != 3 {
		t.Fatal("fixture")
	}
	var encoded string
	json.Unmarshal(data[2], &encoded)
	pub, _ := hex.DecodeString(encoded)
	if !signed(data[1], "storage-observer-unit-test", pub) {
		t.Fatal("signature")
	}
	p, s := parseDoc(data[0]), parseDoc(data[1])
	if !mandateOK(p) {
		t.Fatal("mandate", len(p))
	}
	task := Task{Instance: str(p["instance_id"]), Admission: sha([]byte("ready"))}
	now, _ := time.Parse(time.RFC3339, "2026-11-28T12:00:00Z")
	r, err := evaluateAt(context.Background(), task, data[0], data[1], now)
	if err != nil || parseDoc(r)["state"] != "allowed" {
		t.Fatal("positive", err, len(s))
	}
	if _, err = evaluateAt(context.Background(), task, data[0], data[1], now.Add(24*time.Hour)); err == nil {
		t.Fatal("expired")
	}
	for _, edit := range []func(obj){
		func(m obj) { asMap(list(m["volumes"])[0])["mounted"] = false },
		func(m obj) { asMap(list(m["volumes"])[0])["free_inodes"] = json.Number("0") },
		func(m obj) { asMap(list(m["volumes"])[0])["free_bytes"] = json.Number("1") },
		func(m obj) { asMap(list(m["components"])[0])["state"] = "unavailable" },
		func(m obj) { asMap(list(m["postgres"])[0])["relation_scope"] = "unsafe" },
		func(m obj) { asMap(m["critical_services"])["editorial_db"] = "blocked" },
		func(m obj) { asMap(m["data_class_bytes"])["extra"] = json.Number("10") },
	} {
		s = parseDoc(data[1])
		edit(asMap(s["metrics"]))
		if _, e = evaluateAt(context.Background(), task, data[0], canon(s), now); e == nil {
			t.Fatal("false positive")
		}
	}
}

func TestMandateLifetime(t *testing.T) {
	for _, test := range []struct {
		raw string
		ok  bool
	}{
		{"{}", true}, {"{\"delegation_ttl_seconds\":46800}", true},
		{"{\"delegation_ttl_seconds\":86400}", true},
		{"{\"delegation_ttl_seconds\":86401}", false},
		{"{\"delegation_ttl_seconds\":39599}", false},
		{"{\"delegation_ttl_seconds\":null}", false},
		{"{\"delegation_ttl_seconds\":true}", false},
		{"{\"delegation_ttl_seconds\":\"46800\"}", false},
		{"{\"delegation_ttl_seconds\":46800.5}", false},
	} {
		m := parseDoc([]byte(test.raw))
		if m == nil {
			if test.ok {
				t.Fatalf("valid schedule rejected %s", test.raw)
			}
			t.Logf("parser rejected %s", test.raw)
			continue
		}
		m["interval_seconds"] = json.Number("39600")
		if scheduleOK(m, 86400, 604800) != test.ok || scheduleOK(m, 86400, 39600) {
			t.Errorf("wrong schedule decision %s", test.raw)
		}
	}
}
