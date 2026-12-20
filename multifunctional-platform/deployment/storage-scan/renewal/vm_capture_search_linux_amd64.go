package renewal

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"syscall"
	"time"
)

const searchRepositoryMount = "/mnt/search-repository"

var (
	searchCapturePlan    = errors.New("STORAGE_CAPTURE_SEARCH_PLAN_INVALID")
	searchCaptureUnknown = errors.New("STORAGE_CAPTURE_SEARCH_OUTCOME_UNKNOWN")
)

func verifySearchRepository(ctx context.Context, run restoreDocker, cid, repo, src string) error {
	probe, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	raw, e := run(probe, nil, "inspect", "--type", "container", cid)
	if e != nil {
		return e
	}
	var containers []struct {
		ID     string `json:"Id"`
		Mounts []struct {
			Destination, Source string
			RW                  bool
		}
	}
	if json.Unmarshal(raw, &containers) != nil || len(containers) != 1 || containers[0].ID != cid {
		return errors.New("STORAGE_CAPTURE_SEARCH_CONTAINER_INVALID")
	}
	n := 0
	for _, m := range containers[0].Mounts {
		if m.Destination == searchRepositoryMount {
			if !m.RW || m.Source != src {
				return errors.New("STORAGE_CAPTURE_SEARCH_MOUNT_INVALID")
			}
			n++
		}
	}
	if n != 1 {
		return errors.New("STORAGE_CAPTURE_SEARCH_MOUNT_INVALID")
	}
	info, e := searchAPI(ctx, run, cid, "_snapshot/"+repo, "GET", nil)
	if e != nil {
		return e
	}
	settings := object(info[repo])
	if settings["type"] != "fs" || object(settings["settings"])["location"] != searchRepositoryMount {
		return errors.New("STORAGE_CAPTURE_SEARCH_REPOSITORY_INVALID")
	}
	return nil
}

// CaptureSearch requires the coordinator fence, a pinned local container
// and a private checkpoint directory on a separate filesystem.
func CaptureSearch(ctx context.Context, containerID, repository, snapshot, repositorySource, archive string) (document, error) {
	return captureSearch(ctx, containerID, repository, snapshot, repositorySource, archive, localRestoreDocker)
}

func captureSearch(ctx context.Context, cid, repo, snapshot, src, archive string, run restoreDocker) (document, error) {
	cp := filepath.Base(archive)
	if !restoreContainerID.MatchString(cid) || !searchSnapshotName.MatchString(repo) || !searchSnapshotName.MatchString(snapshot) || !searchSnapshotName.MatchString(cp) || run == nil {
		return nil, searchCapturePlan
	}
	for _, path := range []string{src, archive} {
		resolved, e := filepath.EvalSymlinks(path)
		if e != nil || !filepath.IsAbs(path) || path == "/" || resolved != path {
			return nil, searchCapturePlan
		}
	}
	source, e := os.Lstat(src)
	if e != nil || !source.IsDir() {
		return nil, searchCapturePlan
	}
	target, e := os.Lstat(archive)
	if e != nil || !target.IsDir() || target.Sys().(*syscall.Stat_t).Mode&07777 != 0700 || target.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) {
		return nil, searchCapturePlan
	}
	if source.Sys().(*syscall.Stat_t).Dev == target.Sys().(*syscall.Stat_t).Dev {
		return nil, errors.New("NEWS_CHECKPOINT_ARCHIVE_NOT_SEPARATE")
	}
	name := cp + ".elastic-repo.tar"
	out := filepath.Join(archive, name)
	fd, e := syscall.Open(archive, syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_RDONLY|syscall.O_DIRECTORY, 0)
	if e != nil {
		return nil, e
	}
	defer syscall.Close(fd)
	var ds syscall.Stat_t
	if syscall.Fstat(fd, &ds) != nil || ds.Ino != target.Sys().(*syscall.Stat_t).Ino || ds.Dev != target.Sys().(*syscall.Stat_t).Dev {
		return nil, searchCapturePlan
	}
	same := func() bool {
		a, ea := os.Lstat(src)
		b, eb := os.Lstat(archive)
		return ea == nil && eb == nil && os.SameFile(a, source) && os.SameFile(b, target)
	}
	const marker = ".elastic-repo.intent"
	if _, e = os.Lstat(filepath.Join(archive, marker)); !os.IsNotExist(e) {
		return nil, searchCaptureUnknown
	}
	if _, e = os.Lstat(out); !os.IsNotExist(e) {
		return nil, errors.New("NEWS_CHECKPOINT_ARCHIVE_ALREADY_EXISTS")
	}
	if e = verifySearchRepository(ctx, run, cid, repo, src); e != nil {
		return nil, e
	}
	if e = ctx.Err(); e != nil {
		return nil, e
	}
	if !same() {
		return nil, searchCapturePlan
	}
	// From here until the archive is durable a restart must reconcile the
	// snapshot in Elasticsearch. Never resubmit the PUT on a lost response.
	intent := canonical(document{"checkpoint_id": cp, "container_id": cid, "repository": repo, "snapshot": snapshot, "index": searchRestoreIndex})
	if e = linkInput(fd, marker, intent); e != nil {
		return nil, errors.Join(searchCaptureUnknown, e)
	}
	fail := func(err error) (document, error) { return nil, errors.Join(searchCaptureUnknown, err) }
	response, e := searchAPI(ctx, run, cid, "_snapshot/"+repo+"/"+snapshot+"?wait_for_completion=true", "PUT", document{"indices": searchRestoreIndex, "include_global_state": false})
	if e != nil {
		return fail(e)
	}
	info := object(response["snapshot"])
	ids := list(info["indices"])
	uuid, _ := info["uuid"].(string)
	shards := object(info["shards"])
	successful := searchInt(shards["successful"])
	if info["state"] != "SUCCESS" || len(ids) != 1 || ids[0] != searchRestoreIndex || uuid == "" || searchInt(shards["failed"]) != 0 || successful < 1 || info["snapshot"] != nil && info["snapshot"] != snapshot {
		return fail(errors.New("E8_SEARCH_SNAPSHOT_INCOMPLETE"))
	}
	if e = verifySearchRepository(ctx, run, cid, repo, src); e != nil {
		return fail(e)
	}
	if !same() {
		return fail(searchCapturePlan)
	}
	facts, e := captureVolume(ctx, src, out, false)
	if e != nil {
		return fail(e)
	}
	if !same() || !sameInput(fd, marker, intent) {
		return fail(searchCapturePlan)
	}
	if e = syscall.Unlinkat(fd, marker); e != nil {
		return fail(e)
	}
	if e = syscall.Fsync(fd); e != nil {
		return fail(e)
	}
	facts["component_id"] = "elastic-repo"
	facts["artifact"] = name
	facts["artifact_kind"] = "file-volume-tar"
	facts["repository"] = repo
	facts["snapshot"] = snapshot
	facts["snapshot_uuid"] = uuid
	facts["index"] = searchRestoreIndex
	facts["successful_shards"] = successful
	return facts, nil
}
