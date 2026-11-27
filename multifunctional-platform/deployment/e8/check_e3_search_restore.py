"""Rehearse native Temporal visibility snapshots on isolated VM113 Elasticsearch clones."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

IMAGE = "sha256:59cf58dd31db94adca71c93829a25bdd1d031ee80d9816a53880849fa1b706b8"
INDEX = "temporal_visibility_v1_dev"
REPO = "/mnt/search-repository"


def docker(*args, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    return subprocess.run(["docker", *args], input=data, capture_output=True, check=True, timeout=120).stdout


def api(cid, path, *, method="GET", body=None):
    args = ["exec", "-i", cid, "curl", "--fail", "--silent", "--show-error", "--max-time", "90", "-X", method]
    if body is not None:
        args.extend(["-H", "Content-Type: application/json", "--data-binary", "@-"])
    return json.loads(docker(*args, "http://127.0.0.1:9200/" + path, payload=body))


def wait_for_search(cid):
    for _ in range(90):
        try:
            status = api(cid, "_cluster/health?wait_for_status=yellow&timeout=2s")
            if not status["timed_out"] and status["status"] in {"green", "yellow"}:
                return
        except subprocess.CalledProcessError:
            pass
        time.sleep(1)
    raise RuntimeError("E8_SEARCH_NOT_READY")


def run(overlay):
    root = Path("/srv/max-postiz-e1")
    if not os.path.ismount(root):
        raise ValueError("E8_DATA_VOLUME_REQUIRED")
    os.umask(0o077)
    work = Path(tempfile.mkdtemp(prefix="e8-search-", dir=root))
    sample = "e3ui-news-elasticsearch-1"
    if docker("inspect", "-f", "{{.Image}}", sample).decode().strip() != IMAGE:
        raise ValueError("E8_SEARCH_IMAGE_MISMATCH")
    mapping = api(sample, INDEX + "/_mapping")[INDEX]["mappings"]
    base = {"services": {"elasticsearch": {"image": IMAGE, "network_mode": "none",
             "mem_limit": "600m", "cpus": 0.75, "environment": {"discovery.type": "single-node",
             "xpack.security.enabled": "false", "ES_JAVA_OPTS": "-Xms128m -Xmx256m"}}}}
    base_path = work / "compose.json"
    base_path.write_text(json.dumps(base))
    started = []
    prefix = work.name
    source = prefix + "-source"
    target = prefix + "-target"
    repository = source + "_search_repository"
    reader_path = work / "reader.json"
    reader_path.write_text(json.dumps({"services": {"elasticsearch": {"volumes": [{
        "type": "volume", "source": "captured_repo", "target": REPO, "read_only": True}]}},
        "volumes": {"captured_repo": {"external": True, "name": repository}}}))

    def compose(project, *args):
        files = ["-f", str(base_path), "-f", str(overlay)]
        if project == target:
            files.extend(["-f", str(reader_path)])
        return docker("compose", "-p", project, *files, *args)

    def start_node(project):
        started.append(project)
        compose(project, "up", "-d", "--pull", "never", "elasticsearch")
        cid = compose(project, "ps", "-q", "elasticsearch").decode().strip()
        wait_for_search(cid)
        return cid

    doc = {"WorkflowId": "synthetic-rollback", "TaskQueue": "synthetic-editorial", "ExecutionStatus": "Running"}
    def verify_doc(cid):
        if (api(cid, INDEX + "/_doc/fixture")["_source"] != doc
                or api(cid, INDEX + "/_mapping")[INDEX]["mappings"] != mapping):
            raise ValueError("E8_SEARCH_RESTORED_DOCUMENT_MISMATCH")

    try:
        cid = start_node(source)
        api(cid, INDEX, method="PUT", body={"settings": {"number_of_shards": 1, "number_of_replicas": 0},
                                            "mappings": mapping})
        api(cid, INDEX + "/_doc/fixture?refresh=true", method="PUT", body=doc)
        api(cid, "_snapshot/rehearsal", method="PUT", body={"type": "fs", "settings": {"location": REPO}})
        snap = api(cid, "_snapshot/rehearsal/before?wait_for_completion=true", method="PUT",
                   body={"indices": INDEX, "include_global_state": False})["snapshot"]
        if snap["state"] != "SUCCESS" or snap["indices"] != [INDEX] or snap["shards"]["failed"]:
            raise ValueError("E8_SEARCH_SNAPSHOT_INCOMPLETE")
        compose(source, "up", "-d", "--no-deps", "--force-recreate", "--pull", "never", "elasticsearch")
        recreated = compose(source, "ps", "-q", "elasticsearch").decode().strip()
        if recreated == cid:
            raise ValueError("E8_SEARCH_RECREATE_REQUIRED")
        wait_for_search(recreated)
        verify_doc(recreated)
        compose(source, "stop", "elasticsearch")

        cid = start_node(target)
        if INDEX in api(cid, "_alias"):
            raise ValueError("E8_SEARCH_EMPTY_TARGET_REQUIRED")
        api(cid, "_snapshot/rehearsal", method="PUT",
            body={"type": "fs", "settings": {"location": REPO, "readonly": True}})
        restored = api(cid, "_snapshot/rehearsal/before/_restore?wait_for_completion=true", method="POST",
                       body={"indices": INDEX, "include_global_state": False})["snapshot"]
        if restored["shards"]["failed"] or restored["shards"]["successful"] != 1:
            raise ValueError("E8_SEARCH_RESTORE_INCOMPLETE")
        verify_doc(cid)
        report = {"image": IMAGE, "snapshot_uuid": snap["uuid"], "index": INDEX,
                  "mapping_sha256": sha256(json.dumps(mapping, sort_keys=True).encode()).hexdigest(),
                  "source_recreated": True, "reader_read_only": True, "restored_docs": api(cid, INDEX + "/_count")["count"]}
        if report["restored_docs"] != 1:
            raise ValueError("E8_SEARCH_DOCUMENT_COUNT_MISMATCH")
        (work / "receipt.json").write_text(json.dumps(report, sort_keys=True))
        print(json.dumps(report, sort_keys=True))
    finally:
        for project in reversed(started):
            compose(project, "down")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("overlay", type=Path)
    run(parser.parse_args().overlay.resolve(strict=True))
