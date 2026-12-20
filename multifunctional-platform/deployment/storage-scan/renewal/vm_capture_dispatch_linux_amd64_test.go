package renewal

import (
	"context"
	"fmt"
	"strings"
	"testing"
)

func dispatchPlan() document {
	cp := "news-vm113-111122223333"
	image := "sha256:" + strings.Repeat("a", 64)
	var writers, services, components []any
	for i := 1; i <= 7; i++ {
		service := fmt.Sprintf("worker-%d", i)
		services = append(services, service)
		writers = append(writers, document{"service": service, "container_id": fmt.Sprintf("%064x", i), "image_id": image, "network_mode": "none"})
	}
	for _, id := range restoreComponents {
		row := document{"component_id": id}
		switch id {
		case "logs", "media", "state", "uploads", "hourly-articles":
			row["kind"] = "file_volume"
			row["source"] = "/data/" + id
		case "redis":
			row["kind"] = "redis_rdb"
			row["image_id"] = image
			row["compose_project"] = "demo"
			row["compose_service"] = "cache"
			row["network_mode"] = "none"
			row["volume_name"] = "cache-data"
			row["source_path"] = "/data/redis"
			row["container_id"] = digest([]byte(id))
		case "elastic-repo":
			row["kind"] = "search_repository"
			row["repository"] = "repo"
			row["snapshot"] = "snap"
			row["repository_source"] = "/data/search"
			row["container_id"] = digest([]byte(id))
		default:
			group, part, _ := strings.Cut(id, "-")
			row["container_id"] = digest([]byte(group))
			row["kind"] = "postgres_roles"
			if part != "roles" {
				row["kind"] = "postgres_database"
				row["database"] = group + "_" + part
			}
		}
		components = append(components, row)
	}
	return document{"schema": "news-coordinated-capture-plan-v1", "instance_id": instance, "profile": "news", "checkpoint_id": cp, "fence_id": "fence-" + cp, "archive_directory": "/srv/news-ru-checkpoint-archive/" + cp, "maintenance_lock": "/run/lock/test", "projects": []any{document{"project": "demo", "writers": writers, "expected_services": services}}, "components": components}
}
func TestCaptureSteps(t *testing.T) {
	p := dispatchPlan()
	if steps, e := captureSteps(p); e != nil || len(steps) != 14 {
		t.Fatal(e)
	}
	archive := p["archive_directory"].(string)
	called := 0
	ok := func(id, path string) (document, error) {
		if path != archive {
			t.Fatal(path)
		}
		called++
		return document{"component_id": id}, nil
	}
	d := captureDrivers{
		file: func(_ context.Context, id, source, path string) (document, error) {
			if source != "/data/"+id {
				t.Fatal(source)
			}
			return ok(id, path)
		},
		pg: func(_ context.Context, id, cid, path string, db *string, timeout int) (document, error) {
			group, part, _ := strings.Cut(id, "-")
			if cid != digest([]byte(group)) || timeout != 30 || (part == "roles") != (db == nil) || db != nil && *db != group+"_"+part {
				t.Fatal(id)
			}
			return ok(id, path)
		},
		redis: func(_ context.Context, cp string, target RedisRdbTarget) (document, error) {
			if cp != p["checkpoint_id"] || target.VolumeName != "cache-data" || target.SourcePath != "/data/redis" || target.ContainerID != digest([]byte("redis")) {
				t.Fatal(target)
			}
			return ok(target.ComponentID, target.ArchiveDirectory)
		},
		search: func(_ context.Context, cid, repo, snap, src, path string) (document, error) {
			if cid != digest([]byte("elastic-repo")) || repo != "repo" || snap != "snap" || src != "/data/search" {
				t.Fatal(cid)
			}
			return ok("elastic-repo", path)
		},
	}
	steps, e := d.steps(p)
	if e != nil || called != 0 {
		t.Fatal(e, called)
	}
	// A later mutation of plan maps cannot redirect the approved callbacks.
	for _, raw := range list(p["components"]) {
		clear(object(raw))
	}
	for _, id := range restoreComponents {
		result, e := steps[id](context.Background())
		if e != nil || result["component_id"] != id {
			t.Fatal(id, e)
		}
	}
	if called != 14 {
		t.Fatal(called)
	}
}
func TestCaptureStepsReject(t *testing.T) {
	for _, mode := range []string{"instance", "fence", "archive", "maintenance", "schema", "extra", "missing", "unknown", "duplicate", "project", "service", "count", "writer", "image", "kind", "network", "redis_extra", "volume", "search", "source", "file", "pg", "pg_extra", "postiz", "db", "mix"} {
		t.Run(mode, func(t *testing.T) {
			p := dispatchPlan()
			rows := list(p["components"])
			m := map[string]document{}
			for _, v := range rows {
				row := object(v)
				m[row["component_id"].(string)] = row
			}
			group := object(list(p["projects"])[0])
			writers := list(group["writers"])
			switch mode {
			case "instance":
				p["instance_id"] = "other"
			case "fence":
				p["fence_id"] = "other"
			case "archive":
				p["archive_directory"] = "/tmp"
			case "maintenance":
				p["maintenance_lock"] = "relative"
			case "schema":
				p["schema"] = nil
			case "extra":
				p["x"] = true
			case "missing":
				p["components"] = rows[1:]
			case "unknown":
				m["logs"]["component_id"] = "other"
			case "duplicate":
				m["logs"]["component_id"] = "state"
			case "project":
				group["project"] = "!"
			case "service":
				list(group["expected_services"])[0] = "other"
			case "count":
				group["writers"] = writers[1:]
				group["expected_services"] = list(group["expected_services"])[1:]
			case "writer":
				object(writers[1])["container_id"] = object(writers[0])["container_id"]
			case "image":
				m["redis"]["image_id"] = "latest"
			case "kind":
				m["redis"]["kind"] = "file_volume"
			case "network":
				m["redis"]["network_mode"] = "-"
			case "redis_extra":
				m["redis"]["redis_cli"] = "other"
			case "volume":
				m["redis"]["volume_name"] = ""
			case "search":
				m["elastic-repo"]["snapshot"] = "../x"
			case "source":
				m["elastic-repo"]["repository_source"] = "/x/../y"
			case "file":
				m["logs"]["source"] = "relative"
			case "pg":
				m["news-0"]["kind"] = "postgres_roles"
			case "pg_extra":
				m["news-roles"]["database"] = "db"
			case "postiz":
				m["postiz-1"]["database"] = "postiz_0"
			case "db":
				m["postiz-0"]["database"] = "postgres"
			case "mix":
				m["postiz-0"]["container_id"] = m["control-0"]["container_id"]
			}
			if steps, e := captureSteps(p); e == nil || steps != nil {
				t.Fatal("unsafe plan")
			}
		})
	}
}
