package renewal

import (
	"bytes"
	"encoding/json"
	"io"
	"unicode/utf8"
)

const captureGuestHash = "c6182102ca481f077a9f2664062b36f83116972edbc8958a8a0411e991397968"

func CaptureRequest(pending, pkg []byte, revision int64, policyHash string) ([]byte, error) {
	if e := CheckCapturePlan(pending, pkg, revision, policyHash); e != nil {
		return nil, e
	}
	return capturePayload(decode(pkg), captureGuestHash)
}

func capturePayload(p document, guestHash string) ([]byte, error) {
	guest, _ := p["guest"].(string)
	cp, _ := p["checkpoint"].(string)
	capture := object(p["capture"])
	plan := object(capture["plan"])
	if guest == "" || digest([]byte(guest)) != guestHash || !checkpointName.MatchString(cp) ||
		plan["instance_id"] != instance || plan["checkpoint_id"] != cp || plan["archive_directory"] != "/srv/news-ru-checkpoint-archive/"+cp {
		return nil, invalidInputs
	}
	return canonical([]any{guest, capture}), nil
}

// Unlike the transfer bridge, guest output may include arrays of diagnostics.
// Reject duplicate decoded keys at every depth, including inside arrays.
func captureValue(dec *json.Decoder, depth int) (any, error) {
	if depth > 64 {
		return nil, invalidInputs
	}
	token, e := dec.Token()
	if e != nil {
		return nil, invalidInputs
	}
	switch token {
	case json.Delim('{'):
		d := document{}
		for dec.More() {
			key, e := dec.Token()
			k, ok := key.(string)
			if e != nil || !ok {
				return nil, invalidInputs
			}
			if _, exists := d[k]; exists {
				return nil, invalidInputs
			}
			d[k], e = captureValue(dec, depth+1)
			if e != nil {
				return nil, e
			}
		}
		if end, e := dec.Token(); e != nil || end != json.Delim('}') {
			return nil, invalidInputs
		}
		return d, nil
	case json.Delim('['):
		items := []any{}
		for dec.More() {
			item, e := captureValue(dec, depth+1)
			if e != nil {
				return nil, e
			}
			items = append(items, item)
		}
		if end, e := dec.Token(); e != nil || end != json.Delim(']') {
			return nil, invalidInputs
		}
		return items, nil
	default:
		return token, nil
	}
}

func captureDocument(raw []byte) (document, error) {
	if !utf8.Valid(raw) {
		return nil, invalidInputs
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	value, e := captureValue(dec, 0)
	if e != nil {
		return nil, e
	}
	if _, e = dec.Token(); e != io.EOF {
		return nil, invalidInputs
	}
	d := object(value)
	if d == nil {
		return nil, invalidInputs
	}
	return d, nil
}

func DryReport(raw []byte) ([]byte, error) {
	d, e := captureDocument(raw)
	if e != nil || d["mode"] != "dry" || d["capture_performed"] != false || number(d["writers"]) != 7 || number(d["components"]) != 14 {
		return nil, invalidInputs
	}
	return canonical(d), nil
}

func CaptureResult(raw []byte) ([]byte, error) {
	d, e := captureDocument(raw)
	if e != nil {
		return nil, e
	}
	if d["mode"] != "capture" || d["outcome"] != "captured" || d["capture_state"] != "captured_unsigned" ||
		number(d["writers"]) != 7 || number(d["components"]) != 14 || number(d["quiescence_checks"]) != 28 {
		return nil, invalidInputs
	}
	return canonical(d), nil
}
