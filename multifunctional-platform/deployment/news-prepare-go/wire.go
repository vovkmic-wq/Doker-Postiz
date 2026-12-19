package prepare

import (
	"bytes"
	"encoding/json"
	"io"
	"unicode/utf8"
)

// Accept only one JSON value with exact keys. encoding/json alone accepts
// duplicate keys, aliases with a different case and later overrides.
func strictObject(data []byte, out any) bool {
	if !utf8.Valid(data) || len(data) > 65536 {
		return false
	}
	d := json.NewDecoder(bytes.NewReader(data))
	d.UseNumber()
	if !walk(d, 0) {
		return false
	}
	if _, err := d.Token(); err != io.EOF {
		return false
	}
	d = json.NewDecoder(bytes.NewReader(data))
	d.DisallowUnknownFields()
	if d.Decode(out) != nil {
		return false
	}
	var original, decoded any
	if json.Unmarshal(data, &original) != nil {
		return false
	}
	b, e := json.Marshal(out)
	if e != nil || json.Unmarshal(b, &decoded) != nil {
		return false
	}
	a, _ := json.Marshal(original)
	b, _ = json.Marshal(decoded)
	return bytes.Equal(a, b)
}
func walk(d *json.Decoder, depth int) bool {
	return walkJSON(d, depth, nil)
}

func walkJSON(d *json.Decoder, depth int, policyPath []string) bool {
	return walkWithNulls(d, depth, policyPath, retentionNull)
}
func walkWithNulls(d *json.Decoder, depth int, policyPath []string, allow func([]string) bool) bool {
	if depth > 16 {
		return false
	}
	t, e := d.Token()
	if e != nil {
		return false
	}
	if t == nil {
		return allow(policyPath)
	}
	delim, ok := t.(json.Delim)
	if !ok {
		return true
	}
	keys := map[string]bool{}
	for d.More() {
		field := ""
		if delim == '{' {
			k, e := d.Token()
			key, ok := k.(string)
			if e != nil || !ok || keys[key] {
				return false
			}
			keys[key] = true
			field = "." + key
		}
		var child []string
		if policyPath != nil {
			child = append(policyPath, field)
		}
		if !walkWithNulls(d, depth+1, child, allow) {
			return false
		}
	}
	end, e := d.Token()
	return e == nil && ((delim == '{' && end == json.Delim('}')) || (delim == '[' && end == json.Delim(']')))
}
