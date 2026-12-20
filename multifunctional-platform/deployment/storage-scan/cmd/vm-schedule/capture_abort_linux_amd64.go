package main

import (
	"bytes"
	"encoding/json"
	"strconv"
)

type writerProof struct {
	attempted bool
	recovered []byte
}

func dryWriterStates(raw []byte) []byte {
	var d struct {
		States json.RawMessage `json:"writer_states"`
	}
	if json.Unmarshal(raw, &d) != nil {
		return nil
	}
	return d.States
}
func (p writerProof) abort(cause error, initial, preview []byte, rev int64) error {
	var report struct {
		Hold json.RawMessage `json:"hold"`
	}
	if json.Unmarshal(preview, &report) != nil || rev <= 0 {
		return cause
	}
	h := switchObject(report.Hold)
	if h["polling_state"] != "paused" || h["polling_rev"] != json.Number(strconv.FormatInt(rev, 10)) || h["inflight_poll"] != json.Number("0") || h["active_sources"] != json.Number("0") {
		return cause
	}
	expected := initial
	if p.attempted {
		expected = p.recovered
	}
	if !bytes.Equal(expected, dryWriterStates(preview)) {
		return cause
	}
	var old, now map[string]json.RawMessage
	if json.Unmarshal(initial, &old) != nil || json.Unmarshal(expected, &now) != nil || len(old) != 7 || len(now) != 7 {
		return cause
	}
	for id, state := range now {
		st := switchObject(state)
		at, _ := st["started_at"].(string)
		if !observerDigest.MatchString(id) || old[id] == nil || st["running"] != true || st["status"] != "running" || at == "" {
			return cause
		}
	}
	return &safeCaptureAbort{cause: cause, untouched: !p.attempted}
}
