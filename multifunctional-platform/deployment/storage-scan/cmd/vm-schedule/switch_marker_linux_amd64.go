package main

import (
	"bytes"
	"encoding/json"
	"io"
	"regexp"
	"strconv"
	"unicode/utf8"
)

var suspendedGeneration = regexp.MustCompile("^[0-9a-f]{32}$")

// The manifest can contain nested pins. Reject duplicate keys at every
// level, including alternate JSON escapes for the same key.
func switchObject(raw []byte) map[string]json.Token {
	if len(raw) == 0 || len(raw) > 1<<20 || !utf8.Valid(raw) {
		return nil
	}
	d := json.NewDecoder(bytes.NewReader(raw))
	d.UseNumber()
	top := map[string]json.Token{}
	var walk func(int) (json.Token, bool)
	walk = func(depth int) (json.Token, bool) {
		if depth > 64 {
			return nil, false
		}
		tok, e := d.Token()
		if e != nil {
			return nil, false
		}
		switch tok {
		case json.Delim('{'):
			seen := map[string]bool{}
			for d.More() {
				key, err := d.Token()
				k, ok := key.(string)
				if err != nil || !ok || seen[k] {
					return nil, false
				}
				seen[k] = true
				v, valid := walk(depth + 1)
				if !valid {
					return nil, false
				}
				if depth == 0 {
					top[k] = v
				}
			}
			end, err := d.Token()
			return tok, err == nil && end == json.Delim('}')
		case json.Delim('['):
			for d.More() {
				if _, valid := walk(depth + 1); !valid {
					return nil, false
				}
			}
			end, err := d.Token()
			return tok, err == nil && end == json.Delim(']')
		default:
			return tok, true
		}
	}
	if first, ok := walk(0); !ok || first != json.Delim('{') {
		return nil
	}
	if _, err := d.Token(); err != io.EOF {
		return nil
	}
	return top
}

// validateSwitchState checks byte bindings only. Authorization and signature
// checks remain the responsibility of the generation verifier.
func validateSwitchState(state, manifest, marker, snapshot []byte) error {
	s := switchObject(state)
	m := switchObject(manifest)
	n, ok := m["sequence"].(json.Number)
	if !ok || len(s) != 2 || s["sequence"] != n || s["manifest_sha256"] != sum(manifest) {
		return badRead
	}
	if seq, e := strconv.ParseInt(string(n), 10, 64); e != nil || seq <= 0 {
		return badRead
	}
	mark := switchObject(marker)
	if len(mark) != 2 {
		return badRead
	}
	switch mark["schema"] {
	case "storage-snapshot-suspended-v1":
		generation, _ := mark["generation"].(string)
		if !suspendedGeneration.MatchString(generation) {
			return badRead
		}
	case "storage-snapshot-ready-v1":
		if len(snapshot) == 0 || mark["snapshot_sha256"] != sum(snapshot) {
			return badRead
		}
	default:
		return badRead
	}
	return nil
}
