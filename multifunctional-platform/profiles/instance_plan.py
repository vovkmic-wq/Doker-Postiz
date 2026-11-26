"""Generate dry-run namespace plans and isolated per-instance Compose manifests."""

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


def render_instance_compose(directory: Path, instance_id: str) -> str:
    """Render a paused API + private PostgreSQL instance; no Docker resources are created."""
    plan = build_plan(directory)
    matches = [row for row in plan["instances"] if row["instance_id"] == instance_id]
    if len(matches) != 1:
        raise ValueError("instance id must identify exactly one validated profile")
    row = matches[0]
    db_name = row["database"]["name"]
    # These paths resolve on the operator's host. Secret contents are never read or emitted.
    return f'''name: {row["compose_project"]}
services:
  postgres:
    image: ${{EDITORIAL_POSTGRES_IMAGE:?Set an approved PostgreSQL image by digest}}
    environment:
      POSTGRES_DB: {db_name}
      POSTGRES_USER: editorial
      POSTGRES_PASSWORD_FILE: /run/secrets/postgres_password
    secrets:
      - postgres_password
    volumes:
      - postgres_data:/var/lib/postgresql/data
    networks:
      - private
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U editorial -d {db_name}"]
      interval: 10s
      timeout: 3s
      retries: 5
    restart: unless-stopped
  profile-api:
    image: ${{EDITORIAL_PLATFORM_IMAGE:?Set the verified shared 0.15.28 image ID or digest}}
    command: ["profile-api"]
    environment:
      EDITORIAL_ROOT: /srv/editorial
      PROFILE_CONTROL_DATABASE_URL_FILE: /run/secrets/profile_control_dsn
      PROFILE_CONTROL_DATABASE_NAME: {db_name}
      PROFILE_CONTROL_DATABASE_HOST: postgres
      PROFILE_API_HOST: 0.0.0.0
      PROFILE_API_PORT: "18092"
    secrets:
      - profile_control_dsn
    volumes:
      - ${{EDITORIAL_ROOT_DIR:?Set an instance-local 0.15.28 configuration directory}}:/srv/editorial:ro
    networks:
      - private
    depends_on:
      profile-control-init:
        condition: service_completed_successfully
    expose:
      - "18092"
    restart: unless-stopped
    read_only: true
    tmpfs:
      - /tmp:uid=10001,gid=10001,mode=1777,size=16m
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
  profile-control-init:
    image: ${{EDITORIAL_PLATFORM_IMAGE:?Set the verified shared 0.15.28 image ID or digest}}
    command: ["profile-control-init"]
    environment:
      PROFILE_CONTROL_DATABASE_URL_FILE: /run/secrets/profile_control_dsn
      PROFILE_CONTROL_DATABASE_NAME: {db_name}
      PROFILE_CONTROL_DATABASE_HOST: postgres
    secrets:
      - profile_control_dsn
    networks:
      - private
    depends_on:
      postgres:
        condition: service_healthy
    restart: "no"
    read_only: true
    tmpfs:
      - /tmp:uid=10001,gid=10001,mode=1777,size=8m
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
networks:
  private:
    internal: true
volumes:
  postgres_data:
secrets:
  postgres_password:
    file: ${{EDITORIAL_POSTGRES_PASSWORD_FILE:?Set an ignored local password file}}
  profile_control_dsn:
    file: ${{EDITORIAL_PROFILE_CONTROL_DSN_FILE:?Set an ignored local database DSN file}}
'''


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "examples"
    if len(sys.argv) > 2:
        print(render_instance_compose(root, sys.argv[2]), end="")
    else:
        print(json.dumps(build_plan(root), ensure_ascii=False, sort_keys=True))
