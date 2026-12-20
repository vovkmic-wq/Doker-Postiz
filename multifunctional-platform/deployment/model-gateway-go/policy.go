package main

import (
	"bytes"
	"crypto/sha256"
	_ "embed"
	"encoding/json"
	"fmt"
	"io"
	"reflect"
	"regexp"
	"strings"
	"unicode/utf8"
)

const writer = "qwen35-9b"
const reviewer = "qwen25-coder-7b"
const separator = "\nTask type: draft\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n"

type obj = map[string]any

//go:embed formats.json
var schemas []byte
var formats = func() obj {
	var m obj
	if json.Unmarshal(schemas, &m) != nil {
		panic("schema")
	}
	return m
}()

type policy struct {
	models                            map[string]int
	request, response, rate, parallel int
}

func decode(b []byte) (obj, bool) {
	var m obj
	d := json.NewDecoder(bytes.NewReader(b))
	d.UseNumber()
	ok := utf8.Valid(b) && d.Decode(&m) == nil && m != nil && d.Decode(new(any)) == io.EOF
	return m, ok
}
func integer(v any, low, high int) int {
	n, ok := v.(json.Number)
	if ok {
		i, e := n.Int64()
		if e == nil && i >= int64(low) && i <= int64(high) {
			return int(i)
		}
	}
	return low - 1
}
func text(v any) string { s, _ := v.(string); return s }
func parse(b []byte) (policy, bool) {
	m, ok := decode(b)
	limits, _ := m["allowed_models"].(obj)
	p := policy{map[string]int{}, integer(m["max_request_bytes"], 1024, 4<<20), integer(m["max_response_bytes"], 1024, 8<<20), integer(m["requests_per_minute"], 1, 120), integer(m["max_concurrency"], 1, 4)}
	for _, id := range []string{writer, reviewer} {
		p.models[id] = integer(limits[id], 1, 4096)
		if p.models[id] == 0 {
			return p, false
		}
	}
	return p, ok && len(m) == 8 && len(limits) == 2 && m["schema"] == "news-model-gateway-policy-v1" && regexp.MustCompile("^[a-z][a-z0-9-]{2,47}$").MatchString(text(m["instance_id"])) && reflect.DeepEqual(m["operations"], []any{"GET /v1/models", "POST /v1/chat/completions"}) && p.request >= 1024 && p.response >= 1024 && p.rate > 0 && p.parallel > 0
}
func valid(m obj, p policy) bool {
	model := text(m["model"])
	limit := p.models[model]
	if limit == 0 {
		return false
	}
	msgs, _ := m["messages"].([]any)
	if len(msgs) < 1 || len(msgs) > 128 {
		return false
	}
	for _, item := range msgs {
		msg, _ := item.(obj)
		_, ok := msg["content"].(string)
		if !ok || len(msg) != 2 {
			return false
		}
		switch msg["role"] {
		case "system", "user", "assistant":
		default:
			return false
		}
	}
	for k, v := range m {
		switch k {
		case "model", "messages":
		case "store":
			if v != false {
				return false
			}
		case "chat_template_kwargs":
			if model != writer || !reflect.DeepEqual(v, obj{"enable_thinking": false}) {
				return false
			}
		case "stream_options":
			if !reflect.DeepEqual(v, obj{"include_usage": true}) {
				return false
			}
		case "response_format":
			if !reflect.DeepEqual(v, obj{"type": "text"}) && !reflect.DeepEqual(v, obj{"type": "json_object"}) {
				return false
			}
		case "stream":
			if _, ok := v.(bool); !ok {
				return false
			}
		case "max_tokens":
			if integer(v, 1, limit) < 1 {
				return false
			}
		case "top_k":
			if integer(v, 1, 4096) < 1 {
				return false
			}
		case "n":
			if integer(v, 1, 1) != 1 {
				return false
			}
		case "seed":
			if integer(v, 0, 2147483647) < 0 {
				return false
			}
		case "temperature", "top_p", "frequency_penalty", "presence_penalty":
			if v == nil {
				continue
			}
			num, ok := v.(json.Number)
			n, e := num.Float64()
			if !ok || e != nil || n < -2 || n > 2 || k == "temperature" && n < 0 || k == "top_p" && (n <= 0 || n > 1) {
				return false
			}
		case "stop":
			if _, ok := v.(string); ok {
				continue
			}
			a, ok := v.([]any)
			if !ok || len(a) > 4 {
				return false
			}
			for _, s := range a {
				if st, ok := s.(string); !ok || utf8.RuneCountInString(st) > 128 {
					return false
				}
			}
		default:
			return false
		}
	}
	return true
}

var pins = map[string]string{
	"v18": "464101075b2146a546e3d06e8bbcc39f0462c2bb26f30ed41111883028465680",
	"v17": "eead0c4c8ebf84a91282f281f4b85283927c71f194699c2fbebb6cdb4916c16d",
	"v16": "513a8068d91d17d077ab1cca2024e6271ab0767cdfa3e76ed6de088b9cac810b",
	"v14": "f5ccec3710499cb70058883518f975e55787a641f2350d1b2e5cc6725e74844d",
	"v12": "71ea492e9eeb69f7de87f98b9aade21870921cb6a9b105d0c087f2b33611e7be",
}

func instructionHash(s string) string { return fmt.Sprintf("%x", sha256.Sum256([]byte(s))) }

func scopeFormat() obj {
	return obj{"type": "json_schema", "json_schema": obj{"name": "news_review_scope_v2", "strict": true, "schema": obj{
		"type": "object", "additionalProperties": false, "required": []string{"verified", "issues"},
		"properties": obj{"verified": obj{"type": "boolean"}, "issues": obj{"type": "array", "maxItems": 1, "items": obj{"type": "string", "maxLength": 160}}},
	}}}
}

func linkedFormat() obj {
	// Decode a private copy. Other requests still use the immutable V18 schema.
	var local obj
	if err := json.Unmarshal(schemas, &local); err != nil {
		panic(err)
	}
	format := local["2"].(obj)
	contract := format["json_schema"].(obj)
	contract["name"] = "news_linked_v1"
	schema := contract["schema"].(obj)
	props := schema["properties"].(obj)
	props["segments"].(obj)["minItems"] = 1
	props["segments"].(obj)["maxItems"] = 1
	props["evidence_ids"] = obj{"type": "array", "minItems": 1, "maxItems": 1, "items": obj{"type": "array", "minItems": 1, "maxItems": 3, "items": obj{"type": "integer", "minimum": 1}}}
	props["payload"].(obj)["properties"].(obj)["optional_trailing_segments"] = obj{"enum": []int{0}}
	schema["required"] = []string{"title", "segments", "evidence_ids", "decision", "confidence", "reason_codes", "payload"}
	return format
}

func project(m obj, p policy) {
	delete(m, "store")
	if !reflect.DeepEqual(m["response_format"], obj{"type": "json_object"}) {
		return
	}
	if m["model"] == reviewer {
		n := p.models[reviewer]
		if v, ok := m["max_tokens"]; ok {
			n = integer(v, 1, n)
		}
		m["max_tokens"] = min(n, 512)
		m["response_format"] = formats["review"]
		if msgs, ok := m["messages"].([]any); ok && len(msgs) > 0 {
			last, _ := msgs[len(msgs)-1].(obj)
			head, body, found := strings.Cut(text(last["content"]), strings.Replace(separator, "draft", "verify", 1))
			if found && last["role"] == "user" && instructionHash(head) == "cfe00b5583a75ebbfad72fc1cd73284e270910ec5f85c320dde5a5e2e596760b" {
				if data, valid := decode([]byte(body)); valid && data["news_ru_draft_contract_version"] == "news-ru-draft-segments-v18" {
					m["response_format"] = scopeFormat()
				}
			}
		}
		return
	}
	msgs := m["messages"].([]any)
	last := msgs[len(msgs)-1].(obj)
	prefix, body, ok := strings.Cut(text(last["content"]), separator)
	if !ok || last["role"] != "user" {
		return
	}
	// Evidence-v2 adds trusted instructions after the single-line material.
	// Require every suffix exactly. Never ignore arbitrary trailing text.
	if instructionHash(prefix) == "6260232f7612675e8541a1bcd820a946b4a117dddc7a02d4ffef6484d6d6f8fa" {
		lines := strings.Split(body, "\n")
		if len(lines) != 2 && len(lines) != 3 {
			return
		}
		if len(lines) == 3 && instructionHash(lines[1]) != "c7de5d7465c0caa362021544324892190d1d85d8caf1684ed5947f72b96bc47f" {
			return
		}
		if instructionHash(lines[len(lines)-1]) != "546c8fac33bb48b8bf389dddbe2416a92389f0e23a5e945e1158cd4b147ce060" {
			return
		}
		if data, valid := decode([]byte(lines[0])); valid && data["news_ru_draft_contract_version"] == "news-ru-draft-segments-v18" {
			m["response_format"] = formats["2"]
		}
		return
	}
	data, valid := decode([]byte(body))
	if !valid {
		return
	}
	hash := fmt.Sprintf("%x", sha256.Sum256([]byte(prefix)))
	if hash == "aa963b6708b1decbb9a22d798141aaea64583d74a6acf0838be9001c9071f6a8" && m["model"] == writer && data["news_ru_draft_contract_version"] == "news-ru-draft-segments-v18" {
		format := linkedFormat()
		contract := format["json_schema"].(obj)
		contract["name"] = "news_selective_v3"
		limit := p.models[writer]
		if v, ok := m["max_tokens"]; ok {
			limit = integer(v, 1, limit)
		}
		m["max_tokens"] = min(limit, 512)
		props := contract["schema"].(obj)["properties"].(obj)
		props["segments"].(obj)["maxItems"] = 3
		props["evidence_ids"].(obj)["maxItems"] = 3
		m["response_format"] = format
		return
	}
	if hash == "175b1832e4dc405a0b2c1359929d57ac4b70222ad1a22088ea2e22d2e685632a" && m["model"] == writer && data["news_ru_draft_contract_version"] == "news-ru-draft-segments-v18" {
		m["response_format"] = linkedFormat()
		return
	}
	if hash == "d8d4bde085076a7879c23cdd20a701739dae763a41211fc3543172a1622faccc" {
		if len(data) != 1 {
			return
		}
		fields, _ := data["rewrite"].(obj)
		if len(fields) == 0 {
			return
		}
		keys := []string{}
		props := obj{}
		// Keep the incoming field order in the required list, as the Python contract does.
		dec := json.NewDecoder(strings.NewReader(body))
		for _, want := range []any{json.Delim('{'), "rewrite", json.Delim('{')} {
			if got, err := dec.Token(); err != nil || got != want {
				return
			}
		}
		for dec.More() {
			token, err := dec.Token()
			key, ok := token.(string)
			if err != nil || !ok || props[key] != nil || dec.Decode(new(json.RawMessage)) != nil {
				return
			}
			switch key {
			case "title", "text1", "text2":
			case "text":
				if len(fields) != 1 {
					return
				}
			default:
				return
			}
			keys = append(keys, key)
			props[key] = obj{"type": "string", "maxLength": 160}
		}
		if len(keys) == len(fields) {
			m["response_format"] = obj{"type": "json_schema", "json_schema": obj{"name": "news_copy_repair", "strict": true, "schema": obj{"type": "object", "properties": props, "required": keys, "additionalProperties": false}}}
		}
		return
	}
	ver, ok := strings.CutPrefix(text(data["news_ru_draft_contract_version"]), "news-ru-draft-segments-")
	if !ok {
		return
	}
	switch ver {
	case "v15":
		ver = "v14"
	case "v13":
		ver = "v12"
	}
	if hash == pins[ver] {
		key := "2"
		if ver == "v12" {
			key = "4"
		}
		m["response_format"] = formats[key]
	}
}
