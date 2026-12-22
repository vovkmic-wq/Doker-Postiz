package main

import (
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"sync/atomic"
	"testing"
)

type fake func(*http.Request) (*http.Response, error)

func (f fake) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }
func settings(t *testing.T) *gateway {
	p, ok := parse([]byte(`{"schema":"news-model-gateway-policy-v1","instance_id":"test-instance","operations":["GET /v1/models","POST /v1/chat/completions"],"allowed_models":{"qwen35-9b":1024,"qwen25-coder-7b":1024},"max_request_bytes":65536,"max_response_bytes":1024,"requests_per_minute":60,"max_concurrency":1}`))
	if !ok {
		t.Fatal("policy")
	}
	return &gateway{p: p, token: strings.Repeat("x", 32), slots: make(chan struct{}, 1)}
}
func post(g *gateway, token, b string) *httptest.ResponseRecorder {
	r := httptest.NewRequest("POST", "/v1/chat/completions", strings.NewReader(b))
	r.Header.Set("Authorization", "Bearer "+token)
	w := httptest.NewRecorder()
	g.ServeHTTP(w, r)
	return w
}
func TestPythonReference(t *testing.T) {
	b, e := os.ReadFile("reference.json")
	if e != nil {
		t.Fatal(e)
	}
	var cases []struct {
		Prompt, Model, Expected string
		Context                 obj
	}
	if json.Unmarshal(b, &cases) != nil || len(cases) != 8 {
		t.Fatal("fixture")
	}
	g := settings(t)
	for _, c := range cases {
		prompt, e := os.ReadFile("../../profiles/prompts/" + c.Prompt)
		if e != nil {
			t.Fatal(e)
		}
		ctx, _ := json.Marshal(c.Context)
		msg := obj{"role": "user", "content": strings.TrimSpace(strings.ReplaceAll(string(prompt), "\r\n", "\n")) + separator + string(ctx)}
		req := obj{"model": c.Model, "messages": []any{msg}, "store": false, "response_format": obj{"type": "json_object"}}
		for _, altered := range []bool{false, true} {
			if altered {
				msg["content"] = "!" + text(msg["content"])
			}
			client := &http.Client{Transport: fake(func(r *http.Request) (*http.Response, error) {
				if r.Header.Get("Authorization") != "" || r.URL.String() != upstream+"/chat/completions" {
					t.Fatal("boundary")
				}
				body, _ := io.ReadAll(r.Body)
				m, _ := decode(body)
				if _, exists := m["store"]; exists {
					t.Fatal("store")
				}
				projected, _ := json.Marshal(m["response_format"])
				if c.Model == reviewer && integer(m["max_tokens"], 1, 512) != 512 {
					t.Fatal("review limit")
				}
				if (fmt.Sprintf("%x", sha256.Sum256(projected)) == c.Expected) != (!altered || c.Model == reviewer) {
					t.Fatal(c.Prompt, string(projected))
				}
				return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader("{}"))}, nil
			})}
			g.remote = nil
			g.local = nil
			if c.Model == writer {
				g.local = client
			} else {
				g.remote = client
			}
			data, _ := json.Marshal(req)
			if post(g, g.token, string(data)).Code != 200 {
				t.Fatal(c.Prompt)
			}
		}
	}
}

const basic = `{"model":"qwen35-9b","messages":[{"role":"user","content":"тест"}]}`

func TestLimitsAndUnknown(t *testing.T) {
	g := settings(t)
	var n atomic.Int32
	g.remote = &http.Client{Transport: fake(func(r *http.Request) (*http.Response, error) { n.Add(1); return nil, errors.New("lost") })}
	if post(g, "other", basic).Code != 401 || post(g, g.token, strings.Repeat("x", 65537)).Code != 413 {
		t.Fatal("boundary")
	}
	for _, extra := range []string{`"tools":[]`, `"max_tokens":1025`, `"store":true`, `"n":2`, `"stream":1`, `"top_p":0`, `"response_format":{"type":"json_schema"}`, `"chat_template_kwargs":{"enable_thinking":true}`} {
		if post(g, g.token, "{"+extra+","+basic[1:]).Code != 422 {
			t.Fatal(extra)
		}
	}
	if post(g, g.token, strings.Replace(basic, writer, "other", 1)).Code != 422 || n.Load() != 0 {
		t.Fatal("model")
	}
	g.p.rate = 1
	w := post(g, g.token, basic)
	if w.Code != 503 || !strings.Contains(w.Body.String(), "UPSTREAM_UNKNOWN") || post(g, g.token, basic).Code != 429 || n.Load() != 1 || len(g.slots) != 0 {
		t.Fatal("unknown")
	}
}
func TestStreaming(t *testing.T) {
	g := settings(t)
	for _, size := range []int{20, 1025} {
		g.remote = &http.Client{Transport: fake(func(r *http.Request) (*http.Response, error) {
			return &http.Response{StatusCode: 200, Header: http.Header{"Content-Type": {"text/event-stream"}, "Set-Cookie": {"secret"}}, Body: io.NopCloser(strings.NewReader(strings.Repeat("x", size)))}, nil
		})}
		if size > 1024 && post(g, g.token, basic).Code != 502 {
			t.Fatal("cap")
		}
		func() {
			defer func() {
				v := recover()
				if (size > 1024 && v != http.ErrAbortHandler) || (size <= 1024 && v != nil) {
					t.Fatal(v)
				}
			}()
			w := post(g, g.token, `{"stream":true,`+basic[1:])
			if size > 1024 || w.Body.Len() != size || w.Header().Get("Set-Cookie") != "" {
				t.Fatal("stream")
			}
		}()
		if len(g.slots) != 0 {
			t.Fatal("leak")
		}
	}
}

func TestReserveGateway(t *testing.T) {
	t.Setenv("NEWS_MINISTRAL", "reserve")
	g := settings(t)
	g.remote = &http.Client{Transport: fake(func(*http.Request) (*http.Response, error) { t.Fatal("reserve contacted"); return nil, nil })}
	g.local = &http.Client{Transport: fake(func(*http.Request) (*http.Response, error) {
		return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(`{"data":[{"id":"qwen35-9b"}]}`))}, nil
	})}
	for _, path := range []string{"/health/ready", "/v1/models"} {
		r := httptest.NewRequest("GET", path, nil)
		r.Header.Set("Authorization", "Bearer "+g.token)
		w := httptest.NewRecorder()
		g.ServeHTTP(w, r)
		if w.Code != 200 || strings.Contains(w.Body.String(), reviewer) {
			t.Fatal(path, w.Code, w.Body.String())
		}
	}
	if w := post(g, g.token, `{"model":"qwen25-coder-7b","messages":[{"role":"user","content":"test"}]}`); w.Code != 403 {
		t.Fatal(w.Code)
	}
}
