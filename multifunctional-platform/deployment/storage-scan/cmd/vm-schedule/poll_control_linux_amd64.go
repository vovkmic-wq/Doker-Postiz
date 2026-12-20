package main

import (
	"context"
	"encoding/json"
	"fmt"
	"os/exec"
	"path/filepath"
	"syscall"
	"time"
)

const pollDigest = "d000cb30a5c865078ec07d30b8cec8d647080fd656acc57756bbab156200d603"
const pollNetwork = "913a19a349992953f4e3be56c86e4680c767a23c0b71a9f5595bf36bacacc3cc"
const pollDSN = "/srv/max-postiz-e1/news-ru-production-vm113/instance-secrets/news-ru-production-vm113/profile_control_dsn"

func validControlFile(st syscall.Stat_t) bool {
	return st.Mode&syscall.S_IFMT == syscall.S_IFREG && st.Mode&07777 == 0600 && st.Uid == 10001 && st.Gid == 10001 && st.Nlink == 1 && st.Size > 0 && st.Size <= 4096
}
func controlTool(ctx context.Context, identity string) (*exec.Cmd, error) {
	base := "/usr/local/libexec"
	name := "news113-pollcontrol-" + pollDigest[:8]
	d, e := switchDir(base, false)
	if e != nil {
		return nil, badRead
	}
	defer d.Close()
	if hash, e := checkpointFileDigest(d, name); e != nil || hash != pollDigest {
		return nil, badRead
	}
	dir, e := switchDir(filepath.Dir(pollDSN), false)
	if e != nil {
		return nil, badRead
	}
	defer dir.Close()
	fd, e := syscall.Openat(int(dir.Fd()), filepath.Base(pollDSN), switchFlags|syscall.O_RDONLY, 0)
	if e != nil {
		return nil, badRead
	}
	defer syscall.Close(fd)
	var st syscall.Stat_t
	if syscall.Fstat(fd, &st) != nil || !validControlFile(st) {
		return nil, badRead
	}
	net, e := checkpointRun("/usr/bin/docker", "network", "inspect", "-f", "{{.Internal}} {{.Id}}", "news-ru-vm113-control-private")
	if e != nil || net != "true "+pollNetwork {
		return nil, badRead
	}
	return exec.CommandContext(ctx, "/usr/bin/docker", "run", "--rm", "-i", "--pull=never", "--network="+pollNetwork, "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges", "--pids-limit=24", "--memory=256m", "--mount", "type=bind,src="+pollDSN+",dst=/run/control,readonly", "--mount", "type=bind,src="+filepath.Join(base, name)+",dst=/run/poll,readonly", "--entrypoint", "/run/poll", "sha256:6c74dae9f1faed6b1c0a5cadbf44ef6970c82c79a11325e6854eea257b4e622a", identity), nil
}
func probeRevision(raw []byte, count int, line string) (int64, error) {
	var report struct {
		Hold struct {
			Revision int64 `json:"polling_rev"`
		} `json:"hold"`
	}
	var rev, sources, active int64
	if json.Unmarshal(raw, &report) != nil {
		return 0, badRead
	}
	n, e := fmt.Sscanf(line, "POLLING %d %d %d", &rev, &sources, &active)
	if n != 3 || e != nil || rev <= 0 || rev != report.Hold.Revision || sources != int64(count) || active < 0 || active > sources || line != fmt.Sprintf("POLLING %d %d %d\n", rev, sources, active) {
		return 0, badRead
	}
	return rev, nil
}
func probeControl(raw []byte, count int) (int64, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	cmd, e := controlTool(ctx, "probe")
	if e != nil {
		return 0, e
	}
	out, e := cmd.Output()
	if e != nil {
		return 0, badRead
	}
	return probeRevision(raw, count, string(out))
}
