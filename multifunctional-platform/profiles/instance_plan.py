"""Generate a dry-run namespace plan; this never creates Docker resources."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys

from validate_profiles import validate_directory


VOLUME_ROLES = ("postgres", "postiz", "assets", "raw", "receipts", "browser", "weights")


def build_plan(directory: Path) -> dict:
    entries = validate_directory(directory)
    rows = []
    all_names = set()
    for entry in entries:
        instance_id = entry["instance_id"]
        if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
            raise ValueError("instance id cannot be used as an isolated Compose project name")
        names = {role: f"{instance_id}_{role}" for role in VOLUME_ROLES}
        network = f"{instance_id}_default"
        if set(names.values()) & all_names or network in all_names:
            raise ValueError("namespace collision across profile instances")
        all_names.update(names.values())
        all_names.add(network)
        config_path = directory / entry["file"]
        config = json.loads(config_path.read_text(encoding="utf-8"))
        canonical = json.dumps(config, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        config_sha256 = hashlib.sha256(canonical).hexdigest()
        rows.append({
            "instance_id": instance_id,
            "profile": entry["profile"],
            "config_revision": f"sha256:{config_sha256}",
            "compose_project": instance_id,
            "network": network,
            "volumes": names,
            "database": {
                "service": "postgres",
                "name": f"{instance_id.replace('-', '_')}_editorial",
                "volume": names["postgres"],
            },
            "state": "paused",
            "target_bindings": [],
            "secret_source": "external-secret-files",
        })
    if len({row["compose_project"] for row in rows}) != len(rows):
        raise ValueError("duplicate Compose project name")
    plan = {"plan_version": 1, "resources_created": False, "instances": rows}
    plan_bytes = json.dumps(plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    plan["plan_revision"] = f"sha256:{hashlib.sha256(plan_bytes).hexdigest()}"
    return plan


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "examples"
    print(json.dumps(build_plan(root), ensure_ascii=False, sort_keys=True))
