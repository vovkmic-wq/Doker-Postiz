package renewal

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"time"
)

// Avoid reading environment, labels unrelated to Compose, and health logs.
const writerFormat = `{"id":{{json .Id}},"project":{{json (index .Config.Labels "com.docker.compose.project")}},"service":{{json (index .Config.Labels "com.docker.compose.service")}},"image":{{json .Image}},"network":{{json .HostConfig.NetworkMode}},"policy":{{json .HostConfig.RestartPolicy.Name}},"restart":{{json .RestartCount}},"status":{{json .State.Status}},"running":{{json .State.Running}},"pid":{{json .State.Pid}},"start":{{json .State.StartedAt}},"end":{{json .State.FinishedAt}},"exit":{{json .State.ExitCode}},"error":{{json .State.Error}},"oom":{{json .State.OOMKilled}},"paused":{{json .State.Paused}},"dead":{{json .State.Dead}},"restarting":{{json .State.Restarting}}}`
const writerListFormat = `{{.ID}} {{.Label "com.docker.compose.service"}}`
const writerBootPath = "/proc/sys/kernel/random/boot_id"

var (
	writerChanged     = errors.New("STORAGE_FENCE_WRITER_CHANGED")
	writerRecovery    = errors.New("STORAGE_FENCE_WRITER_RECOVERY_FAILED")
	writerRosterError = errors.New("STORAGE_FENCE_WRITER_ROSTER_CHANGED")
	writerDrainError  = errors.New("STORAGE_FENCE_WRITER_NOT_DRAINED")
)

type writerGeneration struct {
	started, finished   string
	status              string
	running, oom        bool
	pid, restarts, exit int64
}
type fenceWriter struct {
	LiveWriter
	initial, terminal writerGeneration
	group             string
	attempted         bool
}
type writerSupervisor struct {
	boot string
	run  restoreDocker
	read func(string) ([]byte, error)
}

func fencePlan(groups []any) ([]fenceWriter, error) {
	var writers []fenceWriter
	projects, ids := map[string]bool{}, map[string]bool{}
	for _, v := range groups {
		g := object(v)
		name, _ := g["project"].(string)
		expected := list(g["expected_services"])
		rows := list(g["writers"])
		if len(g) != 3 || !searchSnapshotName.MatchString(name) || projects[name] || len(rows) == 0 || len(rows) != len(expected) {
			return nil, badBinding
		}
		projects[name] = true
		pending := map[string]bool{}
		for _, x := range expected {
			service, _ := x.(string)
			if !searchSnapshotName.MatchString(service) || pending[service] {
				return nil, badBinding
			}
			pending[service] = true
		}
		for _, raw := range rows {
			row := object(raw)
			id, _ := row["container_id"].(string)
			service, _ := row["service"].(string)
			image, _ := row["image_id"].(string)
			network, _ := row["network_mode"].(string)
			if len(row) != 4 || !pending[service] || !shaPattern.MatchString(id) || ids[id] || !engineImage.MatchString(image) || !captureID.MatchString(network) {
				return nil, badBinding
			}
			delete(pending, service)
			ids[id] = true
			writers = append(writers, fenceWriter{LiveWriter: LiveWriter{name, service, id, image, network}})
		}
	}
	if len(writers) != 7 {
		return nil, badBinding
	}
	return writers, nil
}

func (s writerSupervisor) host() error {
	b, e := s.read(writerBootPath)
	if e != nil || !bootID.MatchString(s.boot) || strings.TrimSpace(string(b)) != s.boot {
		return errors.New("STORAGE_FENCE_HOST_GENERATION_CHANGED")
	}
	return nil
}

func (s writerSupervisor) docker(ctx context.Context, args ...string) ([]byte, error) {
	if e := ctx.Err(); e != nil {
		return nil, e
	}
	ctx, cancel := context.WithTimeout(ctx, 25*time.Second)
	defer cancel()
	return s.run(ctx, nil, args...)
}

func (s writerSupervisor) roster(ctx context.Context, ws []fenceWriter, only string) error {
	if e := s.host(); e != nil {
		return e
	}
	apps := map[string]map[string]string{}
	for _, w := range ws {
		if only != "" && w.Project != only {
			continue
		}
		if apps[w.Project] == nil {
			apps[w.Project] = map[string]string{}
		}
		apps[w.Project][w.Service] = w.ID
	}
	for name, expected := range apps {
		raw, e := s.docker(ctx, "ps", "--all", "--no-trunc", "--filter", "label=com.docker.compose.project="+name, "--format", writerListFormat)
		if e != nil {
			return writerRosterError
		}
		seen := map[string]bool{}
		for _, line := range strings.Split(strings.TrimSuffix(string(raw), "\n"), "\n") {
			id, key, _ := strings.Cut(line, " ")
			if want, ok := expected[key]; ok {
				if id != want || seen[key] {
					return writerRosterError
				}
				seen[key] = true
			}
		}
		if len(seen) != len(expected) {
			return writerRosterError
		}
	}
	return nil
}

func (s writerSupervisor) inspect(ctx context.Context, ws []fenceWriter) ([]writerGeneration, error) {
	args := []string{"inspect", "--type", "container", "--format", writerFormat}
	for _, w := range ws {
		args = append(args, w.ID)
	}
	raw, e := s.docker(ctx, args...)
	lines := bytes.Split(bytes.TrimSpace(raw), []byte("\n"))
	if e != nil || len(lines) != len(ws) {
		return nil, writerChanged
	}
	out := make([]writerGeneration, len(ws))
	for i, line := range lines {
		w := ws[i]
		d, e := captureDocument(line)
		if e != nil || d["id"] != w.ID || d["project"] != w.Project || d["service"] != w.Service || d["image"] != w.Image || d["network"] != w.Network ||
			(d["policy"] != "no" && d["policy"] != "unless-stopped") || d["paused"] != false || d["restarting"] != false || d["dead"] != false || d["error"] != "" {
			return nil, writerChanged
		}
		var g writerGeneration
		var ok bool
		g.oom, ok = d["oom"].(bool)
		if !ok {
			return nil, writerChanged
		}
		g.started, _ = d["start"].(string)
		g.finished, _ = d["end"].(string)
		if stamp(g.started).IsZero() || g.finished == "" {
			return nil, writerChanged
		}
		for key, target := range map[string]*int64{"pid": &g.pid, "restart": &g.restarts, "exit": &g.exit} {
			n, _ := d[key].(json.Number)
			value, err := n.Int64()
			if err != nil || value < 0 {
				return nil, writerChanged
			}
			*target = value
		}
		if g.exit > 255 {
			return nil, writerChanged
		}
		if g.pid > 0 {
			if d["running"] != true || d["status"] != "running" {
				return nil, writerChanged
			}
		} else if d["status"] != "exited" || d["running"] != false || stamp(g.finished).IsZero() {
			return nil, writerChanged
		}
		g.status = d["status"].(string)
		g.running = d["running"].(bool)
		out[i] = g
		// Expose the observed OOM only for stop diagnostics. A failed
		// inspection never supplies a trusted terminal for recovery.
		if g.oom {
			return out, writerChanged
		}
	}
	return out, nil
}

func (s writerSupervisor) cgroup(w fenceWriter) (string, error) {
	raw, e := s.read(fmt.Sprintf("/proc/%d/cgroup", w.initial.pid))
	if e != nil {
		return "", writerDrainError
	}
	path := ""
	for _, line := range strings.Split(string(raw), "\n") {
		if v, ok := strings.CutPrefix(line, "0::"); ok {
			if path != "" || !filepath.IsAbs(v) || filepath.Clean(v) != v || !strings.Contains(v, w.ID) {
				return "", writerDrainError
			}
			path = "/sys/fs/cgroup" + v
		}
	}
	if path == "" {
		return "", writerDrainError
	}
	return path, nil
}

func (s writerSupervisor) drained(w fenceWriter) bool {
	raw, e := s.read(w.group + "/cgroup.events")
	if errors.Is(e, os.ErrNotExist) {
		_, e = os.Lstat(w.group)
		return errors.Is(e, os.ErrNotExist)
	}
	if e != nil {
		return false
	}
	found := false
	for _, line := range strings.Split(strings.TrimSpace(string(raw)), "\n") {
		f := strings.Fields(line)
		if len(f) != 2 {
			return false
		}
		if f[0] == "populated" {
			if found || f[1] != "0" {
				return false
			}
			found = true
		}
	}
	return found
}

func (s writerSupervisor) stop(ctx context.Context, w *fenceWriter, stops *[]document, arm func() error) error {
	one := []fenceWriter{*w}
	cur, e := s.inspect(ctx, one)
	if e != nil || cur[0] != w.initial || s.host() != nil {
		return writerChanged
	}
	if e := ctx.Err(); e != nil {
		return e
	}
	if arm != nil {
		if e := arm(); e != nil {
			return e
		}
	}
	// Once submitted, give this one stop its bounded deadline even if the
	// caller cancels. Otherwise readback could race an in-flight stop.
	w.attempted = true
	_, stopErr := s.docker(context.WithoutCancel(ctx), "stop", "--time", "10", w.ID)
	// A failed call may already have stopped Docker. Read once before recovery.
	cur, e = s.inspect(context.WithoutCancel(ctx), one)
	if stops != nil && len(cur) == 1 && cur[0].pid == 0 && cur[0].started == w.initial.started && cur[0].restarts == w.initial.restarts {
		terminal := cur[0]
		*stops = append(*stops, document{"service": w.Service, "status": terminal.status, "exit_code": terminal.exit, "oom_killed": terminal.oom})
	}
	if e != nil || cur[0].pid != 0 || cur[0].started != w.initial.started || cur[0].restarts != w.initial.restarts || !s.drained(*w) {
		return errors.Join(stopErr, writerDrainError)
	}
	clean := cur[0].exit == 0 || cur[0].exit == 143
	if stopErr == nil || clean {
		w.terminal = cur[0]
	}
	if stopErr != nil {
		return stopErr
	}
	if !clean {
		return writerDrainError
	}
	return nil
}

// Never retry a start on a lost response. Reconcile only the exact attempted
// IDs, in reverse order. A failure must not prevent recovery of another ID.
func (s writerSupervisor) recover(ctx context.Context, ws []fenceWriter, report bool) (document, error) {
	var err error
	for i := len(ws) - 1; i >= 0; i-- {
		w := ws[i]
		if !w.attempted {
			continue
		}
		if s.roster(ctx, ws, w.Project) != nil {
			err = writerRecovery
			continue
		}
		cur, e := s.inspect(ctx, ws[i:i+1])
		if e != nil {
			err = writerRecovery
			continue
		}
		if cur[0] == w.initial {
			// A dispatched stop can still be in flight. An unchanged process
			// alone cannot prove that the stop failed without side effects.
			err = writerRecovery
			continue
		}
		if w.terminal.started == "" || cur[0] != w.terminal || !s.drained(w) || s.host() != nil {
			err = writerRecovery
			continue
		}
		_, startErr := s.docker(ctx, "start", w.ID)
		now, e := s.inspect(ctx, ws[i:i+1])
		if startErr != nil || e != nil || now[0].pid == 0 || now[0].started == w.initial.started {
			err = writerRecovery
			continue
		}
		ws[i].initial = now[0]
	}
	if s.roster(ctx, ws, "") != nil {
		return nil, writerRecovery
	}
	final, e := s.inspect(ctx, ws)
	if e != nil || s.host() != nil || err != nil {
		return nil, writerRecovery
	}
	states := document{}
	for i, w := range ws {
		if final[i].pid == 0 || final[i] != w.initial {
			return nil, writerRecovery
		}
		if report {
			states[w.ID] = document{"running": final[i].running, "started_at": final[i].started, "status": final[i].status}
		} else {
			states[w.ID] = document{"running": final[i].running, "started_at": final[i].started, "restart_count": final[i].restarts}
		}
	}
	return states, nil
}

// The outer coordinator owns the maintenance lock, pause and PostgreSQL probe.
func writerFence(ctx context.Context, groups []any, boot string, run restoreDocker, stopped, quiescent func() error) captureFence {
	return (writerSupervisor{boot, run, os.ReadFile}).hold(ctx, groups, stopped, quiescent)
}

func writerFenceReport(ctx context.Context, groups []any, boot string, run restoreDocker, stopped, quiescent func() error, stops *[]document) captureFence {
	if stops == nil {
		stops = new([]document)
	}
	return (writerSupervisor{boot, run, os.ReadFile}).holdReport(ctx, groups, stopped, quiescent, stops)
}

func (s writerSupervisor) hold(ctx context.Context, groups []any, stopped, quiescent func() error) captureFence {
	return s.holdReport(ctx, groups, stopped, quiescent, nil)
}

func (s writerSupervisor) holdReport(ctx context.Context, groups []any, stopped, quiescent func() error, stops *[]document) captureFence {
	return s.holdGuarded(ctx, groups, stopped, quiescent, stops, nil, nil, nil, nil)
}
func (s writerSupervisor) holdGuarded(ctx context.Context, groups []any, stopped, quiescent func() error, stops *[]document, expected document, before, arm func() error, recovered func(document)) captureFence {
	var used atomic.Bool
	return func(body func(func() (string, error)) error) (readback document, err error) {
		if !used.CompareAndSwap(false, true) || body == nil || s.read == nil || s.run == nil || stopped == nil || quiescent == nil {
			return nil, badCapture
		}
		ws, e := fencePlan(groups)
		if e != nil {
			return nil, e
		}
		if e = s.roster(ctx, ws, ""); e != nil {
			return nil, e
		}
		initial, e := s.inspect(ctx, ws)
		if e != nil {
			return nil, e
		}
		for i, g := range initial {
			if expected != nil && object(expected[ws[i].ID])["started_at"] != g.started {
				return nil, writerChanged
			}
			if g.pid == 0 {
				return nil, errors.New("NEWS_CAPTURE_WRITER_NOT_RUNNING")
			}
			ws[i].initial = g
			ws[i].group, e = s.cgroup(ws[i])
			if e != nil {
				return nil, e
			}
		}
		if e = s.roster(ctx, ws, ""); e != nil {
			return nil, e
		}
		defer func() {
			states, recoveryErr := s.recover(context.WithoutCancel(ctx), ws, stops != nil)
			if recoveryErr != nil {
				err = errors.Join(err, recoveryErr)
			} else if recovered != nil {
				recovered(states)
			}
			if err == nil {
				readback = states
			}
		}()
		for i := range ws {
			if before != nil {
				if e = before(); e != nil {
					return nil, e
				}
			}
			if e = s.stop(ctx, &ws[i], stops, arm); e != nil {
				return nil, e
			}
			arm = nil
		}
		check := func() error {
			if e := s.roster(ctx, ws, ""); e != nil {
				return e
			}
			cur, e := s.inspect(ctx, ws)
			if e != nil {
				return e
			}
			for i, w := range ws {
				if cur[i] != w.terminal || !s.drained(w) {
					return writerChanged
				}
			}
			return s.host()
		}
		if e = check(); e != nil {
			return nil, e
		}
		if e = stopped(); e != nil {
			return nil, e
		}
		e = body(func() (string, error) {
			if e := quiescent(); e != nil {
				return "", e
			}
			if e := check(); e != nil {
				return "", e
			}
			return utcStamp(time.Now().UTC().Truncate(time.Microsecond)), nil
		})
		if e != nil {
			return nil, e
		}
		return nil, check()
	}
}
