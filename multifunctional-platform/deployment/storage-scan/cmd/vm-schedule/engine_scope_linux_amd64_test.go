package main

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"
	"text/template"
)

func TestPollEntrypoint(t *testing.T) {
	for input, want := range map[string]bool{
		`["/opt/venv/bin/python",["-B","-m","news_poll_runner"]]`:                      true,
		`["/opt/venv/bin/python",["-B","-m","news_ingest_runner"]]`:                    false,
		`["/opt/venv/bin/python",["-B","-m","news_ingest_runner","news_poll_runner"]]`: false,
	} {
		run := func(string, ...string) (string, error) { return input, nil }
		if pollEntrypoint(run, "id") != want {
			t.Fatal(input)
		}
	}
}

func TestDockerBindings(t *testing.T) {
	for _, mode := range []string{"ok", "missing", "two", "stopped", "changed", "label", "image", "admin", "duplicate_admin", "engine_changed", "engine_missing", "ps_error", "inspect_error", "short", "duplicate_pair", "bad_id", "wrong_id", "missing_control", "missing_postiz"} {
		t.Run(mode, func(t *testing.T) {
			a, b, c, d := strings.Repeat("a", 64), strings.Repeat("b", 64), strings.Repeat("c", 64), strings.Repeat("d", 64)
			writers := [][2]string{{"p", "worker"}, {"q", "worker"}}
			engines := map[string]string{"news": c, "redis": d}
			if mode == "duplicate_pair" {
				writers[1] = writers[0]
			}
			if mode == "bad_id" {
				engines["news"] = "--help"
			}
			if mode == "missing_control" || mode == "missing_postiz" {
				delete(engines, "news")
				engines[strings.TrimPrefix(mode, "missing_")] = c
			}
			calls := map[string]int{}
			run := func(path string, args ...string) (string, error) {
				if path != "/usr/bin/docker" {
					t.Fatal(path)
				}
				if args[0] == "ps" {
					if len(args) != 7 || args[1] != "--no-trunc" || args[2] != "--quiet" || args[3] != "--filter" || args[5] != "--filter" || args[6] != "label=com.docker.compose.service=worker" {
						t.Fatal(args)
					}
					switch args[4] {
					case "label=com.docker.compose.project=p":
						calls["p"]++
						switch mode {
						case "missing":
							return "", nil
						case "two":
							return a + "\n" + b, nil
						case "changed":
							if calls["p"] == 2 {
								return d, nil
							}
						case "ps_error":
							return "", errors.New("PRIVATE")
						case "short":
							return a[:12], nil
						}
						return a + "\n", nil
					case "label=com.docker.compose.project=q":
						calls["q"]++
						return b, nil
					default:
						t.Fatal("unscoped ps")
					}
				}
				if args[0] != "inspect" || args[1] != "--type" || args[2] != "container" || args[3] != "--format" || len(args) != 7 {
					t.Fatal(args)
				}
				if mode == "inspect_error" {
					return "", errors.New("PRIVATE")
				}
				tmpl := template.Must(template.New("projection").Funcs(template.FuncMap{"json": func(x any) string { raw, _ := json.Marshal(x); return string(raw) }}).Parse(args[4]))
				var out strings.Builder
				for _, id := range args[5:] {
					if mode == "engine_missing" && id == c {
						continue
					}
					calls[id]++
					p := "p"
					if id == b && mode != "label" {
						p = "q"
					}
					env := []string{"POSTGRES_PASSWORD=PRIVATE", "POSTGRES_USER_SECRET=PRIVATE"}
					if id == c && mode != "admin" && !strings.HasPrefix(mode, "missing_") {
						env = append(env, "POSTGRES_USER=editorial")
						if mode == "duplicate_admin" {
							env = append(env, "POSTGRES_USER=other")
						}
					}
					image := "sha256:" + a
					if mode == "image" && calls[id] == 2 || mode == "engine_changed" && id == c && calls[id] == 2 {
						image = "sha256:" + b
					}
					if mode == "wrong_id" && id == c {
						id = b
					}
					obj := map[string]any{"Id": id, "Image": image, "Config": map[string]any{"Labels": map[string]string{"com.docker.compose.project": p, "com.docker.compose.service": "worker"}, "Env": env}, "State": map[string]bool{"Running": mode != "stopped"}, "HostConfig": map[string]string{"NetworkMode": "none"}}
					if err := tmpl.Execute(&out, obj); err != nil {
						t.Fatal(err)
					}
					out.WriteByte('\n')
				}
				if strings.Contains(out.String(), "PRIVATE") {
					t.Fatal("exposed environment")
				}
				return out.String(), nil
			}
			w, e, err := dockerBindings(run, writers, engines)
			if mode != "ok" {
				if err == nil || strings.Contains(err.Error(), "PRIVATE") || w != nil || e != nil {
					t.Fatal("not fail closed")
				}
				return
			}
			if err != nil || len(w) != 2 || w[0].ID != a || w[1].ID != b || w[1].Project != "q" || w[0].Network != "none" || len(e) != 2 || e["news"].Admin != "editorial" || e["redis"].Admin != "" || e["news"].Image != "sha256:"+a {
				t.Fatal(err)
			}
			for _, key := range []string{"p", "q", a, b, c, d} {
				if calls[key] != 2 {
					t.Fatal(key, calls[key])
				}
			}
		})
	}
}
