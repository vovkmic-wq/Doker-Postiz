package main

import (
	"bytes"
	"context"
	"crypto/subtle"
	"encoding/json"
	"io"
	"net"
	"net/http"
	"os"
	"strings"
	"sync"
	"time"
	"unicode"
	"unicode/utf8"
)

const upstream = "http://llama-router:8083/v1"
const agentVersion = "0.15.28"

type gateway struct {
	p             policy
	token         string
	remote, local *http.Client
	slots         chan struct{}
	mu            sync.Mutex
	hits          []time.Time
}

func (g *gateway) allowed() bool {
	g.mu.Lock()
	defer g.mu.Unlock()
	now := time.Now()
	for len(g.hits) > 0 && now.Sub(g.hits[0]) >= time.Minute {
		g.hits = g.hits[1:]
	}
	if len(g.hits) >= g.p.rate {
		return false
	}
	g.hits = append(g.hits, now)
	return true
}
func reply(w http.ResponseWriter, n int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(n)
	json.NewEncoder(w).Encode(v)
}
func models(ctx context.Context, c *http.Client, required ...string) bool {
	ctx, cancel := context.WithTimeout(ctx, 3*time.Second)
	defer cancel()
	req, _ := http.NewRequestWithContext(ctx, "GET", upstream+"/models", nil)
	res, e := c.Do(req)
	if e != nil {
		return false
	}
	defer res.Body.Close()
	if res.StatusCode/100 != 2 {
		return false
	}
	b, e := io.ReadAll(io.LimitReader(res.Body, 1048577))
	if e != nil || len(b) > 1048576 {
		return false
	}
	m, ok := decode(b)
	if !ok {
		return false
	}
	a, _ := m["data"].([]any)
	ids := map[string]bool{}
	for _, v := range a {
		o, _ := v.(obj)
		ids[text(o["id"])] = true
	}
	for _, k := range required {
		if !ids[k] {
			return false
		}
	}
	return true
}
func (g *gateway) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	ctx := r.Context()
	reserve := os.Getenv("NEWS_MINISTRAL") == "reserve"
	fail := func(n int, code string) { reply(w, n, obj{"code": "MODEL_GATEWAY_" + code}) }
	switch r.Method + " " + r.URL.Path {
	case "GET /health/live":
		reply(w, 200, obj{"state": "live"})
		return
	case "GET /health/ready":
		var ok bool
		if reserve {
			c := g.local
			if c == nil {
				c = g.remote
			}
			ok = models(ctx, c, writer)
		} else if g.local == nil {
			ok = models(ctx, g.remote, writer, reviewer)
		} else {
			ok = models(ctx, g.remote, reviewer) && models(ctx, g.local, writer)
		}
		if ok {
			reply(w, 200, obj{"state": "ready"})
		} else {
			reply(w, 503, obj{"state": "not_ready"})
		}
		return
	case "GET /v1/models", "POST /v1/chat/completions":
	default:
		http.NotFound(w, r)
		return
	}
	if len(r.Header.Values("Authorization")) != 1 || subtle.ConstantTimeCompare([]byte(r.Header.Get("Authorization")), []byte("Bearer "+g.token)) != 1 {
		fail(401, "AUTH_REQUIRED")
		return
	}
	if r.Method == "GET" {
		rows := []obj{}
		for _, id := range []string{reviewer, writer} {
			if reserve && id == reviewer {
				continue
			}
			rows = append(rows, obj{"id": id, "object": "model", "created": 0, "owned_by": "editorial-model-gateway"})
		}
		reply(w, 200, obj{"object": "list", "data": rows})
		return
	}
	if r.ContentLength > int64(g.p.request) {
		fail(413, "REQUEST_TOO_LARGE")
		return
	}
	body, e := io.ReadAll(http.MaxBytesReader(w, r.Body, int64(g.p.request)))
	if e != nil {
		fail(413, "REQUEST_TOO_LARGE")
		return
	}
	if !json.Valid(body) {
		fail(400, "INVALID_REQUEST")
		return
	}
	m, ok := decode(body)
	if reserve && m["model"] == reviewer {
		fail(403, "REVIEWER_RESERVED")
		return
	}
	if !ok || !valid(m, g.p) {
		fail(422, "REQUEST_REJECTED")
		return
	}
	project(m, g.p)
	if !g.allowed() {
		w.Header().Set("Retry-After", "60")
		fail(429, "QUOTA_EXCEEDED")
		return
	}
	select {
	case g.slots <- struct{}{}:
		defer func() { <-g.slots }()
	case <-ctx.Done():
		return
	}
	c := g.remote
	if m["model"] == writer && g.local != nil {
		c = g.local
	}
	payload, e := json.Marshal(m)
	if e != nil {
		fail(422, "REQUEST_REJECTED")
		return
	}
	// One POST only. Never forward the incoming credentials or retry an uncertain outcome.
	req, _ := http.NewRequestWithContext(ctx, "POST", upstream+"/chat/completions", bytes.NewReader(payload))
	req.Header.Set("Accept", "text/event-stream, application/json")
	req.Header.Set("Content-Type", "application/json")
	res, e := c.Do(req)
	if e != nil {
		fail(503, "UPSTREAM_UNKNOWN")
		return
	}
	defer res.Body.Close()
	typ := strings.ToLower(strings.TrimSpace(strings.SplitN(res.Header.Get("Content-Type"), ";", 2)[0]))
	if typ == "" {
		typ = "application/json"
	}
	headers := func() {
		for _, k := range []string{"Retry-After", "X-Request-Id"} {
			if v := res.Header.Get(k); v != "" {
				w.Header().Set(k, v)
			}
		}
		w.Header().Set("Content-Type", typ)
		w.WriteHeader(res.StatusCode)
	}
	if m["stream"] == true && res.StatusCode/100 == 2 && typ == "text/event-stream" {
		headers()
		ctrl := http.NewResponseController(w)
		ctrl.Flush()
		buf := make([]byte, 32768)
		left := g.p.response
		for {
			n, err := res.Body.Read(buf)
			left -= n
			if left < 0 {
				panic(http.ErrAbortHandler)
			}
			if n > 0 {
				if _, e := w.Write(buf[:n]); e != nil || ctrl.Flush() != nil {
					panic(http.ErrAbortHandler)
				}
			}
			if err == io.EOF {
				return
			}
			if err != nil {
				panic(http.ErrAbortHandler)
			}
		}
	}
	data, e := io.ReadAll(io.LimitReader(res.Body, int64(g.p.response)+1))
	if e != nil {
		fail(503, "UPSTREAM_UNKNOWN")
		return
	}
	if len(data) > g.p.response {
		fail(502, "RESPONSE_TOO_LARGE")
		return
	}
	headers()
	w.Write(data)
}
func client(path, expected string) *http.Client {
	t := &http.Transport{DialContext: (&net.Dialer{Timeout: 3 * time.Second}).DialContext, DisableKeepAlives: true}
	if path != "" {
		info, e := os.Lstat(path)
		if e != nil || path != expected || info.Mode()&os.ModeSocket == 0 {
			os.Exit(78)
		}
		t.DialContext = func(ctx context.Context, _, _ string) (net.Conn, error) {
			return (&net.Dialer{Timeout: 3 * time.Second}).DialContext(ctx, "unix", path)
		}
	}
	return &http.Client{Transport: t, Timeout: 600 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
}
func input(key string) []byte {
	path := os.Getenv(key)
	i, e := os.Lstat(path)
	if e != nil || !i.Mode().IsRegular() || i.Size() > 65536 {
		os.Exit(78)
	}
	data, e := os.ReadFile(path)
	if e != nil {
		os.Exit(78)
	}
	return data
}
func main() {
	if len(os.Args) == 2 && os.Args[1] == "healthcheck" {
		c := client("", "")
		c.Timeout = 8 * time.Second
		res, e := c.Get("http://127.0.0.1:8083/health/ready")
		if e != nil || res.StatusCode != 200 {
			os.Exit(1)
		}
		res.Body.Close()
		return
	}
	if os.Getenv("NEWS_AGENT_VERSION") != agentVersion {
		os.Exit(78)
	}
	p, ok := parse(input("MODEL_GATEWAY_POLICY_FILE"))
	token := strings.TrimSpace(string(input("MODEL_GATEWAY_TOKEN_FILE")))
	if !ok || !utf8.ValidString(token) || utf8.RuneCountInString(token) < 32 || strings.IndexFunc(token, unicode.IsSpace) >= 0 {
		os.Exit(78)
	}
	g := &gateway{p: p, token: token, slots: make(chan struct{}, p.parallel)}
	if os.Getenv("NEWS_MINISTRAL") != "reserve" || os.Getenv("MODEL_GATEWAY_LOCAL_QWEN_SOCKET") == "" {
		g.remote = client(os.Getenv("MODEL_GATEWAY_UPSTREAM_SOCKET"), "/run/model-upstream/llama-router.sock")
	}
	if path := os.Getenv("MODEL_GATEWAY_LOCAL_QWEN_SOCKET"); path != "" {
		g.local = client(path, "/run/local-qwen/qwen.sock")
	}
	server := http.Server{Addr: ":8083", Handler: g, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 30 * time.Second, IdleTimeout: 30 * time.Second, MaxHeaderBytes: 16384}
	if server.ListenAndServe() != nil {
		os.Exit(1)
	}
}
