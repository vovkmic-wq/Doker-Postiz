package renewal

import (
	"context"
	"errors"
	"path/filepath"
	"strings"
)

type captureDrivers struct {
	file   func(context.Context, string, string, string) (document, error)
	pg     func(context.Context, string, string, string, *string, int) (document, error)
	redis  func(context.Context, string, RedisRdbTarget) (document, error)
	search func(context.Context, string, string, string, string, string) (document, error)
}

// The caller has already checked the independent plan pin, policy and
// activation. Build all steps before entering the supervisor fence.
func captureSteps(plan document) (map[string]captureStep, error) {
	return (captureDrivers{CaptureFileTarget, CapturePostgres, CaptureRedis, CaptureSearch}).steps(plan)
}

func dispatchText(row document, key string) string { s, _ := row[key].(string); return s }
func dispatchPath(path string) bool {
	return filepath.IsAbs(path) && path != "/" && filepath.Clean(path) == path && !strings.ContainsRune(path, 0)
}

func dispatchRoster(groups []any) bool {
	projects, containers := map[string]bool{}, map[string]bool{}
	for _, v := range groups {
		group := object(v)
		name := dispatchText(group, "project")
		if len(group) != 3 || !searchSnapshotName.MatchString(name) || projects[name] {
			return false
		}
		projects[name] = true
		expected := map[string]bool{}
		for _, entry := range list(group["expected_services"]) {
			service, _ := entry.(string)
			if !searchSnapshotName.MatchString(service) || expected[service] {
				return false
			}
			expected[service] = true
		}
		if len(expected) == 0 {
			return false
		}
		for _, entry := range list(group["writers"]) {
			row := object(entry)
			service, cid := dispatchText(row, "service"), dispatchText(row, "container_id")
			if len(row) != 4 || !expected[service] || !validPin.MatchString(cid) || containers[cid] || !engineImage.MatchString(dispatchText(row, "image_id")) || !restoreFenceID.MatchString(dispatchText(row, "network_mode")) {
				return false
			}
			delete(expected, service)
			containers[cid] = true
		}
		if len(expected) != 0 {
			return false
		}
	}
	return len(containers) == 7
}

func (d captureDrivers) steps(plan document) (map[string]captureStep, error) {
	invalid := errors.New("NEWS_CHECKPOINT_PLAN_INVALID")
	incomplete := errors.New("NEWS_CHECKPOINT_COMPONENT_SET_INCOMPLETE")
	cp := dispatchText(plan, "checkpoint_id")
	archive := dispatchText(plan, "archive_directory")
	if len(plan) != 9 || plan["schema"] != "news-coordinated-capture-plan-v1" || plan["instance_id"] != instance || plan["profile"] != "news" || !checkpointName.MatchString(cp) || plan["fence_id"] != "fence-"+cp || archive != "/srv/news-ru-checkpoint-archive/"+cp || !dispatchPath(dispatchText(plan, "maintenance_lock")) {
		return nil, invalid
	}
	if !dispatchRoster(list(plan["projects"])) {
		return nil, errors.New("NEWS_CHECKPOINT_WRITER_ROSTER_INCOMPLETE")
	}
	components := list(plan["components"])
	if len(components) != len(restoreComponents) {
		return nil, incomplete
	}
	// This also checks role/database container affinity and the two distinct
	// Postiz database names, as required by the restore path.
	if _, _, e := baselineEngines(canonical(document{"plan": plan})); e != nil {
		return nil, invalid
	}
	steps := make(map[string]captureStep, len(components))
	for _, v := range components {
		row := object(v)
		get := func(key string) string { return dispatchText(row, key) }
		id, cid := get("component_id"), get("container_id")
		if steps[id] != nil {
			return nil, incomplete
		}
		switch id {
		case "logs", "media", "state", "uploads", "hourly-articles":
			src := get("source")
			if len(row) != 3 || row["kind"] != "file_volume" || !dispatchPath(src) {
				return nil, invalid
			}
			steps[id] = func(ctx context.Context) (document, error) { return d.file(ctx, id, src, archive) }
		case "news-roles", "control-roles", "postiz-roles", "news-0", "control-0", "postiz-0", "postiz-1":
			var db *string
			if strings.HasSuffix(id, "-roles") {
				if len(row) != 3 || row["kind"] != "postgres_roles" {
					return nil, invalid
				}
			} else {
				if len(row) != 4 || row["kind"] != "postgres_database" {
					return nil, invalid
				}
				name := get("database")
				db = &name
			}
			steps[id] = func(ctx context.Context) (document, error) { return d.pg(ctx, id, cid, archive, db, 30) }
		case "redis":
			target := RedisRdbTarget{ComponentID: id, ContainerID: cid, ImageID: get("image_id"), ComposeProject: get("compose_project"), ComposeService: get("compose_service"), NetworkMode: get("network_mode"), VolumeName: get("volume_name"), SourcePath: get("source_path"), ArchiveDirectory: archive}
			if len(row) != 9 || row["kind"] != "redis_rdb" || !engineImage.MatchString(target.ImageID) || !searchSnapshotName.MatchString(target.ComposeProject) || !searchSnapshotName.MatchString(target.ComposeService) || !redisName.MatchString(target.NetworkMode) || !(searchSnapshotName.MatchString(target.VolumeName) || validPin.MatchString(target.VolumeName)) || !dispatchPath(target.SourcePath) {
				return nil, invalid
			}
			steps[id] = func(ctx context.Context) (document, error) { return d.redis(ctx, cp, target) }
		case "elastic-repo":
			repo, snapshot, src := get("repository"), get("snapshot"), get("repository_source")
			if len(row) != 6 || row["kind"] != "search_repository" || !searchSnapshotName.MatchString(repo) || !searchSnapshotName.MatchString(snapshot) || !dispatchPath(src) {
				return nil, invalid
			}
			steps[id] = func(ctx context.Context) (document, error) { return d.search(ctx, cid, repo, snapshot, src, archive) }
		default:
			return nil, incomplete
		}
	}
	return steps, nil
}
