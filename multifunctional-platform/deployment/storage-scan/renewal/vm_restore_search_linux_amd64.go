package renewal

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"syscall"
	"time"
)

const searchRestoreIndex = "temporal_visibility_v1_dev"

var searchSnapshotName = regexp.MustCompile("^[a-z0-9][a-z0-9_-]{0,62}$")
var errSearchScope = errors.New("STORAGE_RESTORE_SEARCH_SCOPE_MISMATCH")

// Only called on a private scratch tree after the inventory check.
func searchPermissions(ctx context.Context, repo string) error {
	resolved, e := filepath.EvalSymlinks(repo)
	if e != nil || !filepath.IsAbs(repo) || resolved != repo || repo == "/" || strings.ContainsAny(repo, ",\r\n") {
		return errSearchScope
	}
	var rootMount string
	return filepath.WalkDir(repo, func(path string, d os.DirEntry, e error) error {
		if e != nil {
			return e
		}
		if err := ctx.Err(); err != nil {
			return err
		}
		if (!d.IsDir() && !d.Type().IsRegular()) || path == repo && !d.IsDir() {
			return errSearchScope
		}
		fd, e := syscall.Open(path, syscall.O_NOFOLLOW|syscall.O_NONBLOCK|syscall.O_CLOEXEC|syscall.O_RDONLY, 0)
		if e != nil {
			return e
		}
		defer syscall.Close(fd)
		id := mount(fd)
		if path == repo {
			rootMount = id
		}
		var st syscall.Stat_t
		if id == "" || id != rootMount || syscall.Fstat(fd, &st) != nil {
			return errSearchScope
		}
		// Generation 20 has Elasticsearch UID 1000, GID 0. Only permit it
		// inside a verified disposable tree behind a root-only parent.
		if st.Uid != uint32(os.Geteuid()) {
			parent := filepath.Dir(repo)
			fi, err := os.Lstat(parent)
			if os.Geteuid() != 0 || st.Uid != 1000 || st.Gid != 0 || filepath.Base(repo) != "volume" ||
				!strings.HasPrefix(filepath.Base(parent), "news-restore-") || err != nil || !fi.IsDir() ||
				fi.Mode().Perm() != 0700 || fi.Sys().(*syscall.Stat_t).Uid != 0 {
				return errSearchScope
			}
		}
		if d.IsDir() && st.Mode&syscall.S_IFMT == syscall.S_IFDIR {
			return syscall.Fchmod(fd, 0755)
		}
		if d.IsDir() || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Nlink != 1 {
			return errSearchScope
		}
		return syscall.Fchmod(fd, 0644)
	})
}
func searchAPI(ctx context.Context, run restoreDocker, cid, path, method string, body document) (document, error) {
	args := []string{"exec", "-i", cid, "curl", "--fail", "--silent", "--show-error", "--max-time", "90", "-X", method}
	var input io.Reader
	if body != nil {
		args = append(args, "-H", "Content-Type: application/json", "--data-binary", "@-")
		input = bytes.NewReader(canonical(body))
	}
	probe, cancel := context.WithTimeout(ctx, 120*time.Second)
	defer cancel()
	raw, e := run(probe, input, append(args, "http://127.0.0.1:9200/"+path)...)
	if e != nil {
		return nil, e
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	var result document
	if dec.Decode(&result) != nil || result == nil || dec.Decode(new(any)) != io.EOF {
		return nil, errors.New("STORAGE_RESTORE_SEARCH_RESPONSE_INVALID")
	}
	return result, nil
}
func searchInt(v any) int64 {
	switch n := v.(type) {
	case json.Number:
		if i, e := n.Int64(); e == nil {
			return i
		}
	case int:
		return int64(n)
	case int64:
		return n
	}
	return -1
}
func restoreSearch(ctx context.Context, run restoreDocker, image, repo string, detail document) error {
	snapshot, _ := detail["snapshot"].(string)
	uuid, _ := detail["snapshot_uuid"].(string)
	want := searchInt(detail["successful_shards"])
	if !searchSnapshotName.MatchString(snapshot) || detail["index"] != searchRestoreIndex || uuid == "" || want < 1 || !engineImage.MatchString(image) {
		return errSearchScope
	}
	if err := searchPermissions(ctx, repo); err != nil {
		return err
	}
	flags := []string{"--cpus", "0.75", "-e", "discovery.type=single-node", "-e", "xpack.security.enabled=false", "-e", "ES_JAVA_OPTS=-Xms128m -Xmx256m", "-e", "path.repo=/snapshot", "--mount", "type=bind,src=" + repo + ",dst=/snapshot,readonly"}
	return isolatedRestore(ctx, run, image, "700m", flags, nil, func(cid string) error {
		if e := WaitForRestore(ctx, 90*time.Second, func(c context.Context) (bool, error) {
			status, e := searchAPI(c, run, cid, "_cluster/health?wait_for_status=yellow&timeout=2s", "GET", nil)
			return status["status"] == "yellow" || status["status"] == "green", e
		}); e != nil {
			return e
		}
		aliases, e := searchAPI(ctx, run, cid, "_alias", "GET", nil)
		if e != nil {
			return e
		}
		if _, exists := aliases[searchRestoreIndex]; exists {
			return errors.New("STORAGE_RESTORE_SEARCH_TARGET_NOT_EMPTY")
		}
		const registration = "_snapshot/rehearsal"
		if _, e = searchAPI(ctx, run, cid, registration, "PUT", document{"type": "fs", "settings": document{"location": "/snapshot", "readonly": true}}); e != nil {
			return e
		}
		path := registration + "/" + snapshot
		data, e := searchAPI(ctx, run, cid, path, "GET", nil)
		if e != nil {
			return e
		}
		matches := func(row document) bool {
			indices := list(row["indices"])
			shards := object(row["shards"])
			return len(indices) == 1 && indices[0] == searchRestoreIndex && searchInt(shards["successful"]) == want && searchInt(shards["failed"]) == 0
		}
		rows := list(data["snapshots"])
		if len(rows) != 1 || object(rows[0])["uuid"] != uuid || object(rows[0])["state"] != "SUCCESS" || !matches(object(rows[0])) {
			return errors.New("STORAGE_RESTORE_SEARCH_SNAPSHOT_MISMATCH")
		}
		result, e := searchAPI(ctx, run, cid, path+"/_restore?wait_for_completion=true", "POST", document{"indices": searchRestoreIndex, "include_global_state": false})
		if e != nil {
			return e
		}
		count, e := searchAPI(ctx, run, cid, searchRestoreIndex+"/_count", "GET", nil)
		if e != nil {
			return e
		}
		shards := object(count["_shards"])
		if !matches(object(result["snapshot"])) || searchInt(count["count"]) < 0 ||
			searchInt(shards["total"]) != want || searchInt(shards["successful"]) != want || searchInt(shards["failed"]) != 0 {
			return errors.New("STORAGE_RESTORE_SEARCH_READBACK_FAILED")
		}
		return nil
	})
}
