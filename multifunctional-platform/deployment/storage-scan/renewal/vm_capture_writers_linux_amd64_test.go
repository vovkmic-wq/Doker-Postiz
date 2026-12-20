package renewal

import (
	"context"
	"errors"
	"fmt"
	"io"
	"strings"
	"testing"
)

func TestVMWriterFence(t *testing.T) {
	for _, mode := range []string{"session", "session-loss", "session-db", "session-inspect", "session-arm", "session-partial", "session-unknown", "ok", "report", "oom", "bad-plan", "wrong-image", "missing", "duplicate", "offline", "paused", "bad-group", "busy", "stop-lost", "stop-denied", "stop-unknown", "exit137", "drift", "boot", "lost-fence", "pg", "step", "cancel", "start-lost", "start-denied", "replaced", "restart"} {
		t.Run(mode, func(t *testing.T) {
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			const boot = "12345678-0000-0000-0000-000000000000"
			var groups []any
			var ids []string
			state := map[string]document{}
			for j := 0; j < 2; j++ {
				project := fmt.Sprintf("p%d", j)
				var rows, names []any
				for i := j * 4; i < min(j*4+4, 7); i++ {
					id := fmt.Sprintf("%064x", i+1)
					svc := fmt.Sprintf("s%d", i)
					ids = append(ids, id)
					names = append(names, svc)
					rows = append(rows, document{"service": svc, "container_id": id, "image_id": "sha256:" + id, "network_mode": "internal"})
					state[id] = document{"id": id, "service": svc, "project": project, "image": "sha256:" + id, "network": "internal", "policy": "unless-stopped", "restart": 0, "start": "2020-01-01T00:00:00Z", "end": "0001-01-01T00:00:00Z", "exit": 0, "pid": 100 + i, "running": true, "status": "running", "error": "", "oom": false, "dead": false, "paused": false, "restarting": false}
				}
				groups = append(groups, document{"project": project, "writers": rows, "expected_services": names})
			}
			switch mode {
			case "bad-plan":
				object(groups[0])["expected_services"] = []any{"s1"}
			case "wrong-image":
				state[ids[6]]["image"] = "other"
			case "offline":
				r := state[ids[6]]
				r["running"] = false
				r["pid"] = 0
				r["status"] = "exited"
				r["end"] = "2020-01-01T00:01:00Z"
			case "paused":
				state[ids[6]]["paused"] = true
			}
			var stops, starts []string
			notified, probes := 0, 0
			fault := errors.New("injected")
			read := func(path string) ([]byte, error) {
				if path == writerBootPath {
					if mode == "boot" && notified > 0 {
						return nil, fault
					}
					return []byte(boot + "\n"), nil
				}
				if strings.HasPrefix(path, "/proc/") {
					var pid int
					if _, e := fmt.Sscanf(path, "/proc/%d/cgroup", &pid); e != nil {
						t.Fatal(e)
					}
					if mode == "bad-group" && pid == 106 {
						return []byte("0::/other"), nil
					}
					return []byte("0::/system.slice/docker-" + ids[pid-100] + ".scope\n"), nil
				}
				if mode == "busy" && strings.Contains(path, ids[2]) {
					return []byte("populated 1"), nil
				}
				return []byte("populated 0\nfrozen 0\n"), nil
			}
			run := func(ctx context.Context, in io.Reader, args ...string) ([]byte, error) {
				if ctx.Err() != nil {
					t.Fatal("cancelled recovery")
				}
				id := args[len(args)-1]
				r := state[id]
				var b strings.Builder
				switch args[0] {
				case "ps":
					for _, key := range ids {
						x := state[key]
						if !strings.HasSuffix(args[4], "="+x["project"].(string)) || mode == "missing" && key == ids[6] {
							continue
						}
						fmt.Fprintln(&b, key, x["service"])
						if mode == "duplicate" && key == ids[5] {
							fmt.Fprintln(&b, key, x["service"])
						}
					}
				case "inspect":
					if args[4] != writerFormat {
						t.Fatal("scope")
					}
					for _, key := range args[5:] {
						b.Write(canonical(state[key]))
						b.WriteByte('\n')
					}
				case "stop":
					if len(args) != 4 || args[1] != "--time" || args[2] != "10" || r["running"] != true {
						t.Fatal("unsafe stop")
					}
					stops = append(stops, id)
					if id == ids[2] && (mode == "stop-denied" || mode == "session-unknown") {
						return nil, fault
					}
					r["pid"] = 0
					r["status"] = "exited"
					r["running"] = false
					r["end"] = "2020-01-01T00:01:00Z"
					r["exit"] = 143
					if mode == "report" && id == ids[1] {
						r["exit"] = 0
					}
					if id == ids[2] {
						switch mode {
						case "oom":
							r["oom"] = true
							r["exit"] = 137
						case "stop-lost":
							return nil, fault
						case "stop-unknown":
							r["restart"] = 1
							return nil, fault
						case "exit137":
							r["exit"] = 137
						case "drift":
							state[ids[3]]["pid"] = 456
						}
					}
				case "start":
					if r["running"] != false || r["restart"] != 0 || r["image"] != "sha256:"+id || len(args) != 2 {
						t.Fatal("unsafe start")
					}
					starts = append(starts, id)
					if mode == "start-denied" && id == ids[5] {
						return nil, fault
					}
					r["running"] = true
					r["status"] = "running"
					r["pid"] = 500
					r["start"] = "2020-01-01T00:02:00Z"
					if mode == "start-lost" && id == ids[5] {
						return nil, fault
					}
				default:
					t.Fatal("unexpected action")
				}
				return []byte(b.String()), nil
			}
			s := writerSupervisor{boot, run, read}
			notify := func() error {
				notified++
				if len(stops) != 7 {
					t.Fatal("premature release")
				}
				if mode == "lost-fence" {
					return fault
				}
				return nil
			}
			if strings.HasPrefix(mode, "session") {
				pins := quietFixture()
				s.run = func(ctx context.Context, in io.Reader, args ...string) ([]byte, error) {
					if mode == "session-db" && args[0] == "exec" {
						return nil, fault
					}
					if mode == "session-inspect" && args[0] == "inspect" && len(args) == 6 && args[5] == ids[0] {
						return nil, fault
					}
					for _, p := range pins {
						if args[0] == "inspect" && args[1] == "--format={{.Id}}" && args[2] == p.Alias {
							return []byte(p.ContainerID), nil
						}
						if args[0] == "exec" && args[1] == p.ContainerID {
							if args[len(args)-1] != "--command="+quietSQL {
								return []byte(p.User + "|" + p.DB + "|" + p.SystemIdentifier), nil
							}
							probes++
							if mode == "session-loss" && probes == 12 {
								return nil, fault
							}
							return canonical(document{"role": p.User, "database": p.DB, "system_identifier": p.SystemIdentifier, "backend_pid": 123, "stats_visible": true, "transaction_read_only": "on", "client_session_count": 0, "prepared_transaction_count": 0}), nil
						}
					}
					return run(ctx, in, args...)
				}
				c := nativeCapture{groups: groups, pins: pins, steps: map[string]captureStep{}, plan: dispatchPlan()}
				snapshot, e := c.states(ctx, s)
				if e != nil {
					t.Fatal(e)
				}
				calls, after := 0, 0
				for _, id := range restoreComponents {
					c.steps[id] = func(context.Context) (document, error) {
						if notified != 1 || len(stops) != 7 || len(starts) != 0 || after != 1 {
							t.Fatal("unfenced capture")
						}
						calls++
						return document{"component_id": id}, nil
					}
				}
				session := PreparedCapture{c: c, dry: document{"writer_states": snapshot}}
				armed := 0
				arm := func() error {
					if len(stops) != 0 {
						t.Fatal("armed after stop")
					}
					armed++
					if mode == "session-arm" {
						return fault
					}
					return nil
				}
				check := func() error {
					if mode == "session-partial" && len(stops) == 2 {
						return fault
					}
					return nil
				}
				raw, out, e := session.runWith(ctx, check, notify, func() error { after++; return nil }, arm, s)
				if mode == "session-db" || mode == "session-inspect" || mode == "session-arm" {
					if e == nil || len(stops) != 0 || len(starts) != 0 || notified != 0 || armed != map[string]int{"session-arm": 1}[mode] {
						t.Fatal(e, stops, starts, armed)
					}
					return
				}
				if armed != 1 {
					t.Fatal(armed)
				}
				if mode == "session-partial" || mode == "session-unknown" {
					want := 2
					if mode == "session-unknown" {
						want = 3
					}
					if e == nil || calls != 0 || len(stops) != want || len(starts) != 2 || notified != 0 || (len(session.VerifiedRecovery()) != 0) != (mode == "session-partial") {
						t.Fatal(e, stops, starts, notified)
					}
					return
				}
				if len(starts) != 7 || len(stops) != 7 || after != 1 || notified != 1 {
					t.Fatal(starts, stops, after, notified, e)
				}
				if mode == "session-loss" {
					if e == nil || raw != nil || out != nil || calls != 2 {
						t.Fatal(e, calls)
					}
				} else if e != nil || calls != 14 || probes != 84 || decode(out)["capture_sha256"] != digest(raw) {
					t.Fatal(e, calls, probes)
				}
				return
			}
			quiet := func() error {
				probes++
				if mode == "pg" {
					return fault
				}
				return nil
			}
			var reports []document
			fence := s.hold(ctx, groups, notify, quiet)
			if mode != "ok" {
				fence = s.holdReport(ctx, groups, notify, quiet, &reports)
			}
			result, err := fence(func(check func() (string, error)) error {
				for i := 0; i < 28; i++ {
					if i == 1 {
						switch mode {
						case "replaced":
							state[ids[3]]["image"] = "other"
						case "restart":
							state[ids[3]]["restart"] = 1
						case "step":
							return fault
						case "cancel":
							cancel()
						}
					}
					if _, e := check(); e != nil {
						return e
					}
				}
				return nil
			})
			if mode == "ok" || mode == "report" {
				if err != nil || len(result) != 7 || notified != 1 || probes != 28 {
					t.Fatal(err)
				}
				if _, e := vmRoster(groups, result); e != nil {
					t.Fatal(e)
				}
				if mode == "report" {
					for _, id := range ids {
						if string(canonical(result[id])) != string(canonical(document{"running": true, "started_at": "2020-01-01T00:02:00Z", "status": "running"})) {
							t.Fatal(result[id])
						}
					}
				}
			} else if err == nil || result != nil {
				t.Fatal("failure accepted")
			}
			if _, again := fence(func(func() (string, error)) error { return nil }); !errors.Is(again, badCapture) {
				t.Fatal("fence reused")
			}
			wantStops, wantStarts := 7, 7
			switch mode {
			case "bad-plan", "wrong-image", "missing", "duplicate", "offline", "paused", "bad-group":
				wantStops, wantStarts = 0, 0
			case "busy", "stop-denied", "stop-unknown", "oom":
				wantStops, wantStarts = 3, 2
			case "stop-lost", "exit137", "drift":
				wantStops, wantStarts = 3, 3
			case "replaced", "restart":
				wantStarts = 6
			case "boot":
				wantStarts = 0
			}
			if len(stops) != wantStops || len(starts) != wantStarts {
				t.Fatalf("stop %d start %d err %v", len(stops), len(starts), err)
			}
			wantReports := wantStops
			switch mode {
			case "ok":
				wantReports = 0
			case "stop-denied", "stop-unknown":
				wantReports = 2
			}
			if len(reports) != wantReports {
				t.Fatalf("reports %d want %d", len(reports), wantReports)
			}
			for i, r := range reports {
				exit := 143
				if mode == "report" && i == 1 {
					exit = 0
				}
				if (mode == "oom" || mode == "exit137") && i == 2 {
					exit = 137
				}
				if string(canonical(r)) != string(canonical(document{"service": fmt.Sprintf("s%d", i), "status": "exited", "exit_code": exit, "oom_killed": mode == "oom" && i == 2})) {
					t.Fatal(r)
				}
			}
			for i := 1; i < len(starts); i++ {
				if starts[i-1] <= starts[i] {
					t.Fatal("repeat or wrong order")
				}
			}
		})
	}
}
