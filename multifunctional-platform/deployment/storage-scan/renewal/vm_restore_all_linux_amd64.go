package renewal

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"syscall"
	"time"
)

// The caller holds the checkpoint lock and validates the archive UUID before
// and after the restore. No new capture, signature or publication is made here.
func (v VMInput) RestoreIsolated(ctx context.Context, uuid, scratch string, recheck func() error) ([]byte, error) {
	if recheck == nil {
		return nil, badRestoreRequest
	}
	request, e := v.RestoreRequest(uuid)
	if e != nil {
		return nil, e
	}
	req := decode(request)
	archive, _ := req["archive"].(string)
	pin, _ := req["capture_sha256"].(string)
	if filepath.Dir(archive) != "/srv/news-ru-checkpoint-archive" || scratch != "/var/tmp" {
		return nil, badRestoreRequest
	}
	d, e := restoreDirectory(scratch)
	if e != nil {
		return nil, e
	}
	defer d.Close()
	a, e := restoreDirectory(filepath.Dir(archive))
	if e != nil {
		return nil, e
	}
	defer a.Close()
	if mount(int(a.Fd())) == "" || mount(int(d.Fd())) == "" || mount(int(a.Fd())) == mount(int(d.Fd())) {
		return nil, badRestoreRequest
	}
	work, e := os.MkdirTemp(scratch, "news-restore-job-")
	if e != nil {
		return nil, badRestoreRequest
	}
	defer os.Remove(work)
	return restoreAll(ctx, req, archive, pin, work, recheck, time.Now)
}

// RESTORE_ENTRY creates a new wait_ready deadline for each resource probe.
// A retry inside that probe consumes its remaining allowance.
func awaitRestoreStage(sample func() error, sleep func(time.Duration) (time.Duration, error)) error {
	left := 360 * time.Second
	return awaitRestoreCapacity(&left, sample, sleep)
}

func awaitRestoreCapacity(left *time.Duration, sample func() error, sleep func(time.Duration) (time.Duration, error)) error {
	for {
		e := sample()
		if !errors.Is(e, ErrRestorePressure) || *left <= 0 {
			return e
		}
		elapsed, err := sleep(min(*left, time.Second))
		if err != nil {
			return err
		}
		if elapsed <= 0 {
			return ErrRestoreMetrics
		}
		*left -= elapsed
	}
}

func restoreAll(ctx context.Context, req document, archive, pin, work string, recheck func() error, now func() time.Time) (result []byte, failure error) {
	// Only fixed stage names go to the journal. Never log child output or paths.
	stage := "archive"
	defer func() {
		if failure != nil {
			fmt.Fprintln(os.Stderr, "NEWS_RESTORE_STAGE_FAILED", stage)
		}
	}()
	ctx, cancel := context.WithTimeout(ctx, 1200*time.Second)
	defer cancel()
	ready := func() error {
		e := awaitRestoreStage(func() error { return ReadyForRestore(ctx, os.ReadFile) }, func(wait time.Duration) (time.Duration, error) {
			start := time.Now()
			select {
			case <-ctx.Done():
				return 0, ctx.Err()
			case <-time.After(wait):
				return time.Since(start), nil
			}
		})
		if e != nil {
			return e
		}
		var st syscall.Statfs_t
		if syscall.Statfs(work, &st) != nil || st.Bsize <= 0 || st.Bavail <= uint64(2<<30)/uint64(st.Bsize) || st.Ffree < 1024 {
			return ErrRestorePressure
		}
		return recheck()
	}
	if e := ready(); e != nil {
		return nil, e
	}
	capture, facts, paths, e := readRestoreArtifacts(ctx, archive, pin)
	if e != nil {
		return nil, e
	}
	verified := map[string]string{}
	mark := func(key string) { verified[key], _ = facts[key][restoreReceiptField(key)].(string) }
	pg := object(req["postgres"])
	for _, group := range []string{"news", "control", "postiz"} {
		stage = group
		if e := ready(); e != nil {
			return nil, e
		}
		target := object(pg[group])
		image, _ := target["image"].(string)
		admin, _ := target["admin"].(string)
		key := group + "-roles"
		if number(facts[key]["byte_length"]) > 4<<20 {
			return nil, badRestoreRequest
		}
		roles, e := os.ReadFile(paths[key])
		if e != nil || digest(roles) != facts[key]["artifact_sha256"] {
			return nil, restoreArtifactError
		}
		var items []pgRestoreItem
		for i, value := range list(target["databases"]) {
			id := group + "-" + strconv.Itoa(i)
			db, _ := value.(string)
			fingerprint, _ := facts[id]["source_fingerprint_sha256"].(string)
			items = append(items, pgRestoreItem{db, paths[id], fingerprint})
		}
		if e := restorePG(ctx, image, admin, work, roles, items); e != nil {
			return nil, e
		}
		mark(key)
		for i := range items {
			mark(group + "-" + strconv.Itoa(i))
		}
	}
	stage = "redis"
	if e := ready(); e != nil {
		return nil, e
	}
	redis, _ := req["redis_image"].(string)
	if e := restoreRedis(ctx, localRestoreDocker, redis, paths["redis"]); e != nil {
		return nil, e
	}
	mark("redis")
	for _, id := range []string{"hourly-articles", "logs", "media", "state", "uploads", "elastic-repo"} {
		stage = id
		if e := ready(); e != nil {
			return nil, e
		}
		var check func(string) error
		detail := facts[id]
		if id == "elastic-repo" {
			image, _ := req["search_image"].(string)
			check = func(repo string) error { return restoreSearch(ctx, localRestoreDocker, image, repo, detail) }
		}
		expected, _ := detail["source_inventory_sha256"].(string)
		var st syscall.Statfs_t
		n := number(detail["source_entry_count"])
		if syscall.Statfs(work, &st) != nil || st.Bsize <= 0 || n <= 0 || uint64(n)+1024 >= st.Ffree {
			return nil, ErrRestorePressure
		}
		budget := int64(st.Bavail)*st.Bsize - (2 << 30) - n*st.Bsize
		if e := restoreVolume(ctx, paths[id], work, expected, int(n), budget, check); e != nil {
			return nil, e
		}
		mark(id)
	}
	stage = "receipts"
	if e := recheck(); e != nil {
		return nil, e
	}
	if _, _, _, e := readRestoreArtifacts(ctx, archive, pin); e != nil {
		return nil, e
	}
	if e := recheck(); e != nil {
		return nil, e
	}
	return buildRestoreReceipts(capture, verified, now())
}
