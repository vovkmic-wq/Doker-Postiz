package main

import (
	"fmt"
	"strings"
	"testing"
)

func TestValidateSwitchState(t *testing.T) {
	snapshot := []byte(`{"test":1}`)
	manifest := []byte(`{"sequence":42,"pins":{"nested":[1,true,{"value":null}]}}`)
	stateFor := func(seq string, m []byte) []byte {
		return []byte(fmt.Sprintf(`{"sequence":%s,"manifest_sha256":"%s"}`, seq, sum(m)))
	}
	state := stateFor("42", manifest)
	ready := []byte(fmt.Sprintf(`{"snapshot_sha256":"%s","schema":"storage-snapshot-ready-v1"}`, sum(snapshot)))
	suspended := []byte(`{"schema":"storage-snapshot-suspended-v1","generation":"abcdef0123456789abcdef0123456789"}`)
	for _, m := range [][]byte{ready, suspended} {
		if err := validateSwitchState(state, manifest, m, snapshot); err != nil {
			t.Fatal(err)
		}
	}
	if err := validateSwitchState(state, manifest, suspended, nil); err != nil {
		t.Fatal(err)
	}
	reject := func(s, m, k, b []byte) {
		t.Helper()
		if err := validateSwitchState(s, m, k, b); err != badRead {
			t.Fatal("expected badRead", err)
		}
	}
	reject(state, manifest, ready, nil)
	reject(state, manifest, ready, []byte("altered"))
	reject(state, append([]byte(" "), manifest...), ready, snapshot)
	reject(stateFor("41", manifest), manifest, ready, snapshot)
	for _, seq := range []string{"0", "-1", "1.0", "1e1", "null", "true", `"42"`, "[]", "{}", "9223372036854775808"} {
		m := []byte(`{"sequence":` + seq + `}`)
		reject(stateFor(seq, m), m, ready, snapshot)
	}
	for _, raw := range []string{`{"sequence":42,"seque\u006ece":42}`, `{"sequence":42,"x":[{"k":1,"k":2}]}`, `{"sequence":42} []`, `{"sequence":42}!`, `[]`, `null`} {
		m := []byte(raw)
		reject(stateFor("42", m), m, ready, snapshot)
	}
	prefix := func(p string, b []byte) []byte { return []byte("{" + p + "," + string(b[1:])) }
	for _, p := range []string{`"sequence":42`, `"unexpected":null`, `"manifest_sha256":{}`} {
		reject(prefix(p, state), manifest, ready, snapshot)
	}
	for _, p := range []string{`"schema":"storage-snapshot-ready-v1"`, `"extra":1`, `"generation":0`} {
		reject(state, manifest, prefix(p, ready), snapshot)
	}
	for _, v := range []string{`"ABCDEF0123456789ABCDEF0123456789"`, `"abcdef"`, `null`, `{}`, `[]`, `12345678901234567890123456789012`} {
		reject(state, manifest, []byte(`{"schema":"storage-snapshot-suspended-v1","generation":`+v+`}`), snapshot)
	}
	reject(state, manifest, []byte(strings.Replace(string(ready), sum(snapshot), strings.ToUpper(sum(snapshot)), 1)), snapshot)
	reject(state, manifest, []byte(string(ready)+"x"), snapshot)
	reject([]byte(string(state)+"{}"), manifest, ready, snapshot)
}
