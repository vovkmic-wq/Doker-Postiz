package renewal

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"syscall"
	"time"
	"unicode/utf8"
)

type RedisRdbTarget struct {
	ComponentID, ContainerID, ImageID, ComposeProject, ComposeService, NetworkMode, VolumeName, SourcePath, ArchiveDirectory, RedisCLI string
	TimeoutSeconds                                                                                                                     int
	MaxArchiveBytes                                                                                                                    int64
}

var (
	redisName       = regexp.MustCompile("^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
	redisExecutable = regexp.MustCompile("^(?:[A-Za-z0-9_.-]+|/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+)$")
	redisMagic      = regexp.MustCompile("^REDIS[0-9]{4}$")
	redisClients    = regexp.MustCompile("(?m)^connected_clients:([0-9]+)\\r?$")
	redisInvalid    = errors.New("NEWS_CHECKPOINT_REDIS_TARGET_INVALID")
	redisIdentity   = errors.New("NEWS_CHECKPOINT_REDIS_IDENTITY_INVALID")
	redisDumpFailed = errors.New("NEWS_CHECKPOINT_REDIS_RDB_CAPTURE_FAILED")
	redisOversize   = errors.New("NEWS_CHECKPOINT_REDIS_RDB_TOO_LARGE")
	redisExists     = errors.New("NEWS_CHECKPOINT_ARCHIVE_ALREADY_EXISTS")
)

// Avoid collecting container environment variables, arguments or state logs.
const redisInspectFormat = `{"Id":{{json .Id}},"Image":{{json .Image}},"Project":{{json (index .Config.Labels "com.docker.compose.project")}},"Service":{{json (index .Config.Labels "com.docker.compose.service")}},"Network":{{json .HostConfig.NetworkMode}},"Running":{{json .State.Running}},"StartedAt":{{json .State.StartedAt}},"Pid":{{json .State.Pid}},"RestartCount":{{json .RestartCount}},"Mounts":{{json .Mounts}}}`

type redisGeneration struct {
	StartedAt         string
	Pid, RestartCount int64
}

func (t RedisRdbTarget) inspect(ctx context.Context, run restoreDocker) (redisGeneration, error) {
	ctx, cancel := context.WithTimeout(ctx, time.Duration(min(15, t.TimeoutSeconds))*time.Second)
	defer cancel()
	raw, e := run(ctx, nil, "inspect", "--type", "container", "--format", redisInspectFormat, t.ContainerID)
	row, err := captureDocument(raw)
	if e != nil || err != nil || row["Id"] != t.ContainerID || row["Image"] != t.ImageID || row["Project"] != t.ComposeProject || row["Service"] != t.ComposeService || row["Network"] != t.NetworkMode || row["Running"] != true {
		return redisGeneration{}, redisIdentity
	}
	mounts := 0
	for _, v := range list(row["Mounts"]) {
		m := object(v)
		if m["Destination"] != "/data" {
			continue
		}
		if m["Type"] != "volume" || m["Name"] != t.VolumeName || m["Source"] != t.SourcePath || m["RW"] != true {
			return redisGeneration{}, redisIdentity
		}
		mounts++
	}
	if mounts != 1 {
		return redisGeneration{}, redisIdentity
	}
	start, _ := row["StartedAt"].(string)
	restart, _ := row["RestartCount"].(json.Number)
	n, e := restart.Int64()
	pid := number(row["Pid"])
	if start == "" || pid <= 0 || e != nil || n < 0 {
		return redisGeneration{}, errors.New("NEWS_CHECKPOINT_REDIS_GENERATION_INVALID")
	}
	return redisGeneration{start, pid, n}, nil
}

func (t RedisRdbTarget) idle(ctx context.Context, run restoreDocker) error {
	ctx, cancel := context.WithTimeout(ctx, time.Duration(min(15, t.TimeoutSeconds))*time.Second)
	defer cancel()
	raw, e := run(ctx, nil, "exec", t.ContainerID, t.RedisCLI, "--raw", "INFO", "clients")
	if e != nil || !utf8.Valid(raw) {
		return errors.New("NEWS_CHECKPOINT_REDIS_CLIENT_READBACK_FAILED")
	}
	matches := redisClients.FindAllSubmatch(raw, 2)
	if len(matches) != 1 {
		return errors.New("NEWS_CHECKPOINT_REDIS_CLIENT_READBACK_INVALID")
	}
	n, e := strconv.ParseUint(string(matches[0][1]), 10, 64)
	if e != nil || n != 1 {
		return errors.New("NEWS_CHECKPOINT_REDIS_CLIENTS_PRESENT")
	}
	return nil
}

func redisStream(ctx context.Context, t RedisRdbTarget, w io.Writer) error {
	ctx, cancel := context.WithTimeout(ctx, time.Duration(t.TimeoutSeconds)*time.Second)
	defer cancel()
	cmd, e := localRestoreCommand(ctx, nil, "exec", t.ContainerID, t.RedisCLI, "--rdb", "-")
	if e != nil {
		return redisDumpFailed
	}
	pipe, e := cmd.StdoutPipe()
	if e != nil {
		return redisDumpFailed
	}
	if cmd.Start() != nil {
		pipe.Close()
		return redisDumpFailed
	}
	n, e := io.Copy(w, io.LimitReader(pipe, t.MaxArchiveBytes+1))
	if e != nil || n > t.MaxArchiveBytes {
		cancel()
		pipe.Close()
	}
	exit := cmd.Wait()
	if n > t.MaxArchiveBytes {
		return redisOversize
	}
	if exit != nil || e != nil {
		return redisDumpFailed
	}
	return nil
}

func CaptureRedis(ctx context.Context, checkpoint string, target RedisRdbTarget) (document, error) {
	return captureRedis(ctx, checkpoint, target, localRestoreDocker, redisStream)
}
func captureRedis(ctx context.Context, checkpoint string, t RedisRdbTarget, run restoreDocker, dump func(context.Context, RedisRdbTarget, io.Writer) error) (document, error) {
	if t.RedisCLI == "" {
		t.RedisCLI = "redis-cli"
	}
	if t.TimeoutSeconds == 0 {
		t.TimeoutSeconds = 120
	}
	if t.MaxArchiveBytes == 0 {
		t.MaxArchiveBytes = 256 << 20
	}
	if !redisName.MatchString(checkpoint) {
		return nil, errors.New("NEWS_CHECKPOINT_ID_INVALID")
	}
	if !redisName.MatchString(t.ComponentID) {
		return nil, errors.New("NEWS_CHECKPOINT_COMPONENT_ID_INVALID")
	}
	image, ok := strings.CutPrefix(t.ImageID, "sha256:")
	if !ok || !validPin.MatchString(image) || !validPin.MatchString(t.ContainerID) || !redisName.MatchString(t.ComposeProject) || !redisName.MatchString(t.ComposeService) || !redisName.MatchString(t.NetworkMode) || !(redisName.MatchString(t.VolumeName) || validPin.MatchString(t.VolumeName)) || !redisExecutable.MatchString(t.RedisCLI) || filepath.Clean(t.RedisCLI) != t.RedisCLI || strings.HasPrefix(t.RedisCLI, "-") || t.TimeoutSeconds < 1 || t.TimeoutSeconds > 600 || t.MaxArchiveBytes < 9 || t.MaxArchiveBytes > 1<<40 || !filepath.IsAbs(t.SourcePath) {
		return nil, redisInvalid
	}
	if e := ctx.Err(); e != nil {
		return nil, e
	}
	var a, s syscall.Stat_t
	dir, e := restoreDirectory(t.ArchiveDirectory)
	if e != nil {
		return nil, errors.New("NEWS_CHECKPOINT_ARCHIVE_DIRECTORY_INVALID")
	}
	defer dir.Close()
	d := int(dir.Fd())
	if syscall.Fstat(d, &a) != nil || a.Uid != uint32(os.Geteuid()) || a.Mode&07777 != 0700 {
		return nil, errors.New("NEWS_CHECKPOINT_ARCHIVE_DIRECTORY_INVALID")
	}
	source, e := restoreDirectory(t.SourcePath)
	if e != nil {
		return nil, errors.New("NEWS_CHECKPOINT_REDIS_VOLUME_INVALID")
	}
	defer source.Close()
	if syscall.Fstat(int(source.Fd()), &s) != nil {
		return nil, errors.New("NEWS_CHECKPOINT_REDIS_VOLUME_INVALID")
	}
	if a.Dev == s.Dev {
		return nil, errors.New("NEWS_CHECKPOINT_ARCHIVE_NOT_SEPARATE")
	}
	before, e := t.inspect(ctx, run)
	if e != nil {
		return nil, e
	}
	if e = t.idle(ctx, run); e != nil {
		return nil, e
	}
	name := checkpoint + "." + t.ComponentID + ".rdb"
	prior, e := syscall.Openat(d, name, 0x200000|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if e == nil {
		syscall.Close(prior)
		return nil, redisExists
	}
	if e != syscall.ENOENT {
		return nil, redisDumpFailed
	}
	var nonce [16]byte
	if _, e = rand.Read(nonce[:]); e != nil {
		return nil, redisDumpFailed
	}
	tmp := "." + hex.EncodeToString(nonce[:]) + ".rdb.tmp"
	fd, e := syscall.Openat(d, tmp, syscall.O_CLOEXEC|syscall.O_RDWR|syscall.O_CREAT|syscall.O_EXCL|syscall.O_NOFOLLOW, 0600)
	if e != nil {
		return nil, redisDumpFailed
	}
	f := os.NewFile(uintptr(fd), tmp)
	defer f.Close()
	defer syscall.Unlinkat(d, tmp)
	h := sha256.New()
	if e = dump(ctx, t, io.MultiWriter(f, h)); e != nil {
		return nil, e
	}
	if f.Sync() != nil {
		return nil, redisDumpFailed
	}
	st, e := f.Stat()
	if e != nil {
		return nil, redisDumpFailed
	}
	if st.Size() > t.MaxArchiveBytes {
		return nil, redisOversize
	}
	var magic [9]byte
	if _, e = f.ReadAt(magic[:], 0); e != nil || !redisMagic.Match(magic[:]) {
		return nil, errors.New("NEWS_CHECKPOINT_REDIS_RDB_INVALID")
	}
	after, e := t.inspect(ctx, run)
	if e != nil {
		return nil, e
	}
	if before != after {
		return nil, errors.New("NEWS_CHECKPOINT_REDIS_GENERATION_CHANGED")
	}
	if e = t.idle(ctx, run); e != nil {
		return nil, e
	}
	if e = ctx.Err(); e != nil {
		return nil, e
	}
	pin := hex.EncodeToString(h.Sum(nil))
	if checkFile(d, a.Dev, mount(d), tmp, pin, st.Size()) != nil {
		return nil, redisDumpFailed
	}
	if e = publishAt(d, tmp, name); e != nil {
		return nil, e
	}
	return document{"component_id": t.ComponentID, "artifact": name, "artifact_kind": "redis-rdb", "byte_length": json.Number(strconv.FormatInt(st.Size(), 10)), "artifact_sha256": pin}, nil
}
