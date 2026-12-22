package main

import (
	"context"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func TestLocalSocketBoundaries(t *testing.T) {
	path := filepath.Join(t.TempDir(), "router.sock")
	listener, e := net.Listen("unix", path)
	if e != nil {
		t.Fatal(e)
	}
	var calls atomic.Int32
	server := http.Server{Handler: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "" {
			t.Error("credential leaked")
		}
		if r.URL.Path == "/v1/models" {
			io.WriteString(w, `{"data":[{"id":"qwen35-9b"},{"id":"qwen25-coder-7b"}]}`)
			return
		}
		switch calls.Add(1) {
		case 1:
			w.Header().Set("Content-Type", "text/event-stream")
			io.WriteString(w, "data: {}\n\ndata: [DONE]\n\n")
		case 2:
			w.Header().Set("Content-Type", "text/event-stream")
			io.WriteString(w, "data: start\n\n")
			w.(http.Flusher).Flush()
			panic(http.ErrAbortHandler)
		case 3:
			http.Redirect(w, r, "/other", 307)
		default:
			t.Error("unexpected retry")
		}
	})}
	go server.Serve(listener)
	defer server.Close()
	g := settings(t)
	g.remote = client(path, path)
	if !models(context.Background(), g.remote, writer, reviewer) || models(context.Background(), g.remote, "wrong") {
		t.Fatal("readiness")
	}
	front := httptest.NewServer(g)
	defer front.Close()
	front.Client().Timeout = 3 * time.Second
	for i := 1; i <= 3; i++ {
		req, _ := http.NewRequest("POST", front.URL+"/v1/chat/completions", strings.NewReader(`{"stream":true,`+basic[1:]))
		req.Header.Set("Authorization", "Bearer "+g.token)
		res, e := front.Client().Do(req)
		if e != nil {
			t.Fatal(e)
		}
		b, e := io.ReadAll(res.Body)
		res.Body.Close()
		if i == 1 && (e != nil || !strings.Contains(string(b), "[DONE]")) {
			t.Fatal("missing terminal event")
		}
		if i == 2 && (e == nil || strings.Contains(string(b), "[DONE]")) {
			t.Fatal("lost response hidden")
		}
		if i == 3 && (res.StatusCode != 307 || res.Header.Get("Location") != "") {
			t.Fatal("redirect")
		}
	}
	if calls.Load() != 3 {
		t.Fatal("call count")
	}
}
