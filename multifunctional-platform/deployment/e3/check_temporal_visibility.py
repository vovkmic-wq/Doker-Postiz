"""Read VM113 Temporal visibility through all four profile APIs and inspect their search storage."""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

from check_stack_isolation import PROFILES

INDEX = "temporal_visibility_v1_dev"
DATA = "/usr/share/elasticsearch/data"
REPOSITORY = "/mnt/search-repository"


def probe(profile):
    project = "e3ui-" + profile
    search = project + "-elasticsearch-1"
    temporal = project + "-temporal-1"

    def docker(*args):
        return subprocess.check_output(["docker", *args], stderr=subprocess.DEVNULL, timeout=12)

    for name, service in ((search, "elasticsearch"), (temporal, "temporal")):
        labels = json.loads(docker("inspect", "-f", "{{json .Config.Labels}}", name))
        if (labels.get("com.docker.compose.project"), labels.get("com.docker.compose.service")) != (
            project,
            service,
        ):
            raise ValueError("E3_SEARCH_STACK_MISMATCH")
    mounts = json.loads(docker("inspect", "-f", "{{json .Mounts}}", search))
    named_volumes = {m["Destination"]: m["Name"] for m in mounts if m["Type"] == "volume" and m["RW"]}
    status = docker(
        "exec",
        search,
        "curl",
        "-sS",
        "--max-time",
        "4",
        "-o",
        "/dev/null",
        "-w",
        "%{http_code}",
        "-I",
        "http://127.0.0.1:9200/" + INDEX,
    ).decode()
    if status not in {"200", "404"}:
        raise ValueError("E3_VISIBILITY_INDEX_STATUS_UNCONFIRMED")
    try:
        result = docker(
            "exec",
            temporal,
            "temporal",
            "workflow",
            "list",
            "--address",
            "temporal:7233",
            "--namespace",
            "default",
            "--limit",
            "1",
            "--command-timeout",
            "4s",
            "--output",
            "json",
        )
        readable = isinstance(json.loads(result), list)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError):
        readable = False
    return {
        "profile": profile,
        "visibility_index": status == "200",
        "list_workflows": readable,
        "persistent_index": named_volumes.get(DATA) == project + "_search_data",
        "snapshot_volume": named_volumes.get(REPOSITORY) == project + "_search_repository",
    }


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(probe, PROFILES))
    print(json.dumps(rows, sort_keys=True))
    raise SystemExit(0 if all(all(v for k, v in r.items() if k != "profile") for r in rows) else 1)
