"""Create scoped storage-admission inputs for one synthetic E8 worker."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re


_COMPONENTS = (
    "postgres_database", "postgres_wal", "c05_media_raw", "postiz", "temporal",
    "search", "backup_archive", "docker", "temporary",
)


def seed(directory: Path, instance_id: str, *, profile: str = "news") -> dict[str, str]:
    """Write complete, fresh dry-run inputs that admit only this fixture scope."""
    if not isinstance(instance_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise ValueError("E8_STORAGE_INSTANCE_INVALID")
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("E8_STORAGE_DIRECTORY_INVALID")
    consumers_by_profile = {"news": "e8-news-prepare", "finance": "e8-finance-ingest",
                            "recipes": "e5-recipe-planning"}
    if profile not in consumers_by_profile:
        raise ValueError("E8_STORAGE_PROFILE_INVALID")
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    consumer = consumers_by_profile[profile]
    consumers = [consumer]
    policy = {
        "schema": "storage-policy-v1", "policy_id": consumer + "-synthetic",
        "revision": 1, "profile": profile, "mode": "dry_run", "synthetic_only": True,
        "metric_max_age_seconds": 600, "backup_max_age_seconds": 86400,
        "restore_max_age_seconds": 604800,
        "volumes": [{
            "volume_id": "e8-worker", "mount_path": "/srv/editorial",
            "sharing_scope": "instance", "consumers": consumers,
            "hard_free_bytes": 1, "soft_free_bytes": 2,
            "hard_free_inodes": 1, "soft_free_inodes": 2,
            "wal_peak_bytes": 0, "temporary_peak_bytes": 0, "restore_reserve_bytes": 0,
            "log_reserve_bytes": 0, "backup_build_reserve_bytes": 0, "measured_peak_bytes": 0,
            "temporary_peak_inodes": 0, "restore_reserve_inodes": 0,
            "log_reserve_inodes": 0, "backup_build_reserve_inodes": 0,
            "measured_peak_inodes": 0,
        }],
        "data_classes": [],
    }
    snapshot = {
        "schema": "storage-snapshot-v1", "instance_id": instance_id, "profile": profile,
        "observed_at": stamp,
        "volumes": [{"volume_id": "e8-worker", "mount_path": "/srv/editorial", "mounted": True,
                     "consumers": consumers, "total_bytes": 8_000_000_000, "free_bytes": 4_000_000_000,
                     "total_inodes": 1_000_000, "free_inodes": 500_000}],
        "postgres": [{"cluster_id": "e8-fixture-cluster",
                      "database": instance_id.replace("-", "_") + "_editorial",
                      "database_bytes": 0, "wal_bytes": 0,
                      "relation_size_method": "pg_total_relation_size",
                      "relation_scope": "non_toast_user_tables", "relations": []}],
        "components": [{"component_id": name, "volume_id": "e8-worker",
                        "path": "/srv/editorial/" + name, "state": "measured", "bytes": 0, "inodes": 0}
                       for name in _COMPONENTS],
        "data_class_bytes": {},
        "critical_services": {name: "ready" for name in (
            "editorial_db", "job_api", "artifact_store", "durable_attempt_journal",
        )},
        "backup_restore": {"last_verified_backup_at": stamp, "last_restore_test_at": stamp,
                           "last_restore_test_state": "passed"},
    }
    written = {}
    for filename, value in (("policy.json", policy), ("snapshot.json", snapshot)):
        path = directory / filename
        with path.open("x", encoding="utf-8") as stream:
            json.dump(value, stream, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        path.chmod(0o600)
        written[filename] = str(path)
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--instance-id", required=True)
    args = parser.parse_args()
    print(json.dumps(seed(args.directory, args.instance_id), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
