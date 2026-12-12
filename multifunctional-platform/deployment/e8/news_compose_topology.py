"""Offline structural validation for a paused NEWS/control-plane Compose pair."""

from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
import yaml

PLATFORM_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = PLATFORM_ROOT.parent
PROFILES_ROOT = PLATFORM_ROOT / "profiles"
SOURCE_PATHS = (
    "deployment/e8/news_compose_topology.py",
    "profiles/instance_plan.py",
    "profiles/compose.control-plane.yaml",
    "profiles/registry.py",
    "profiles/validate_profiles.py",
    "profiles/profile.schema.json",
    "profiles/recipe_editorial_plan.py",
    "profiles/recipe_task_contract.py",
    "profiles/recept_http.py",
    "contracts/recipes-v1/specs/integration/schemas.json",
)
AGENT_PATHS = ("pyproject.toml", "src/max_postiz_agent/__init__.py")
AGENT_SOURCE_PATHS = AGENT_PATHS  # stable name for existing manifest verifiers
TEMPLATE_FILES = ("finance.json", "news.json", "recipes.json", "science.json", "trend-media.json")
CONTROL_SERVICES = {"platform-image-check", "profile-control-postgres", "profile-control-init"}
NEWS_SERVICES = {"postgres", "editorial-db-init", "profile-api"}
IMAGE_RE = re.compile(
    r"(?:sha256:[a-f0-9]{64}|[a-z0-9][a-z0-9.-]*(?::[0-9]+)?(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)*(?::[A-Za-z0-9_][A-Za-z0-9._-]{0,127})?@sha256:[a-f0-9]{64})\Z"
)
TMPFS_CONTROL = "/tmp:uid=10001,gid=10001,mode=1777,size=8m"  # noqa: S108 - container tmpfs target, not a host temp path
TMPFS_APP = "/tmp:uid=10001,gid=10001,mode=1777,size=16m"  # noqa: S108 - container tmpfs target, not a host temp path
SERVICE_KEYS = {
    "platform-image-check": {
        "logging",
        "image",
        "pull_policy",
        "command",
        "network_mode",
        "read_only",
        "tmpfs",
        "cap_drop",
        "security_opt",
        "restart",
    },
    "profile-control-postgres": {
        "logging",
        "image",
        "environment",
        "secrets",
        "volumes",
        "networks",
        "healthcheck",
        "restart",
    },
    "profile-control-init": {
        "logging",
        "image",
        "pull_policy",
        "command",
        "environment",
        "secrets",
        "networks",
        "depends_on",
        "restart",
        "read_only",
        "tmpfs",
        "cap_drop",
        "security_opt",
    },
    "postgres": {
        "logging",
        "image",
        "environment",
        "secrets",
        "volumes",
        "networks",
        "healthcheck",
        "restart",
    },
    "editorial-db-init": {
        "logging",
        "image",
        "pull_policy",
        "command",
        "environment",
        "secrets",
        "volumes",
        "networks",
        "depends_on",
        "restart",
        "read_only",
        "tmpfs",
        "cap_drop",
        "security_opt",
    },
    "profile-api": {
        "logging",
        "image",
        "pull_policy",
        "command",
        "environment",
        "secrets",
        "volumes",
        "networks",
        "depends_on",
        "expose",
        "restart",
        "read_only",
        "tmpfs",
        "cap_drop",
        "security_opt",
    },
}


class TopologyValidationError(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class UniqueLoader(yaml.SafeLoader):
    pass


def _mapping(loader, node, deep=False):
    loader.flatten_mapping(node)
    out = {}
    for k, v in node.value:
        key = loader.construct_object(k, deep=deep)
        if key in out:
            raise TopologyValidationError("DUPLICATE_YAML_MAPPING_KEY")
        out[key] = loader.construct_object(v, deep=deep)
    return out


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load(text: str, role: str) -> dict:
    loader = UniqueLoader(text)
    try:
        doc = loader.get_single_data()
    except TopologyValidationError:
        raise
    except yaml.YAMLError as exc:
        raise TopologyValidationError(f"{role}_YAML_INVALID") from exc
    finally:
        loader.dispose()
    if (
        not isinstance(doc, dict)
        or not isinstance(doc.get("services"), dict)
        or not isinstance(doc.get("networks"), dict)
    ):
        raise TopologyValidationError(f"{role}_COMPOSE_SHAPE_INVALID")
    return doc


def _nets(svc):
    n = svc.get("networks", [])
    if isinstance(n, list) and all(isinstance(x, str) for x in n):
        return set(n)
    if isinstance(n, dict) and all(isinstance(x, str) for x in n):
        if any(v not in ({}, None) for v in n.values()):
            raise TopologyValidationError("NETWORK_OPTIONS_FORBIDDEN")
        return set(n)
    if n == {}:
        return set()
    raise TopologyValidationError("SERVICE_NETWORKS_INVALID")


def _mount_bind(instance, kind, target):
    root = "${EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}"
    return {
        "type": "bind",
        "source": f"{root}/{instance}/{kind}",
        "target": target,
        "bind": {"create_host_path": False},
    }


def _config_bind():
    return {
        "type": "bind",
        "source": "${EDITORIAL_ROOT_DIR:?Set an instance-local 0.15.28 configuration directory}",
        "target": "/srv/editorial",
        "read_only": True,
        "bind": {"create_host_path": False},
    }


def _expected_fixed_service_fields(name, instance, platform_image, postgres_image):
    db_name = instance.replace("-", "_") + "_editorial"
    logging = {"driver": "json-file", "options": {"max-size": "4m", "max-file": "3"}}
    fields = {"logging": logging}
    if name in {"profile-control-postgres", "postgres"}:
        control = name == "profile-control-postgres"
        fields.update(
            {
                "image": postgres_image,
                "environment": {
                    "POSTGRES_DB": "editorial_control" if control else db_name,
                    "POSTGRES_USER": "profile_control" if control else "editorial",
                    "POSTGRES_PASSWORD_FILE": f"/run/secrets/{'control_postgres_password' if control else 'postgres_password'}",
                },
                "healthcheck": {
                    "test": [
                        "CMD-SHELL",
                        "pg_isready -h 127.0.0.1 -U profile_control -d editorial_control"
                        if control
                        else f"pg_isready -h 127.0.0.1 -U editorial -d {db_name}",
                    ],
                    "interval": "10s",
                    "timeout": "3s",
                    "retries": 5,
                },
                "restart": "unless-stopped",
            }
        )
    elif name == "platform-image-check":
        fields.update(
            {
                "image": platform_image,
                "pull_policy": "never",
                "command": ["version-check"],
                "network_mode": "none",
                "read_only": True,
                "tmpfs": [TMPFS_CONTROL],
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
                "restart": "no",
            }
        )
    elif name == "profile-control-init":
        fields.update(
            {
                "image": platform_image,
                "pull_policy": "never",
                "command": ["profile-control-init"],
                "environment": {
                    "PROFILE_CONTROL_DATABASE_URL_FILE": "/run/secrets/profile_control_admin_dsn",
                    "PROFILE_CONTROL_DATABASE_NAME": "editorial_control",
                    "PROFILE_CONTROL_DATABASE_HOST": "profile-control-postgres",
                },
                "depends_on": {
                    "profile-control-postgres": {"condition": "service_healthy"},
                    "platform-image-check": {"condition": "service_completed_successfully"},
                },
                "restart": "no",
                "read_only": True,
                "tmpfs": [TMPFS_CONTROL],
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
            }
        )
    elif name == "editorial-db-init":
        fields.update(
            {
                "image": platform_image,
                "pull_policy": "never",
                "command": ["editorial-db-init"],
                "environment": {
                    "EDITORIAL_ROOT": "/srv/editorial",
                    "EDITORIAL_INSTANCE_ID": instance,
                    "EDITORIAL_DATABASE_URL_FILE": "/run/secrets/editorial_database_url",
                    "EDITORIAL_DATABASE_NAME": db_name,
                },
                "depends_on": {"postgres": {"condition": "service_healthy"}},
                "restart": "no",
                "read_only": True,
                "tmpfs": [TMPFS_APP],
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
            }
        )
    else:
        fields.update(
            {
                "image": platform_image,
                "pull_policy": "never",
                "command": ["profile-api"],
                "environment": {
                    "EDITORIAL_ROOT": "/srv/editorial",
                    "EDITORIAL_INSTANCE_ID": instance,
                    "EDITORIAL_DATABASE_URL_FILE": "/run/secrets/editorial_database_url",
                    "EDITORIAL_DATABASE_NAME": db_name,
                    "PROFILE_CONTROL_DATABASE_URL_FILE": "/run/secrets/profile_control_dsn",
                    "PROFILE_CONTROL_DATABASE_NAME": "editorial_control",
                    "PROFILE_CONTROL_DATABASE_HOST": "profile-control-postgres",
                    "PROFILE_CONTROL_DATABASE_USER": "api_" + instance.replace("-", "_"),
                    "EDITORIAL_INTERNAL_KEY_FILE": "/run/secrets/editorial_internal_key",
                    "EDITORIAL_OWNER_USER_ID_FILE": "/run/secrets/editorial_owner_user_id",
                    "EDITORIAL_OWNER_ORGANIZATION_ID_FILE": "/run/secrets/editorial_owner_organization_id",
                    "PROFILE_API_HOST": "0.0.0.0",  # noqa: S104 - bound only inside the private container networks
                    "PROFILE_API_PORT": "18092",
                },
                "depends_on": {
                    "editorial-db-init": {"condition": "service_completed_successfully"}
                },
                "expose": ["18092"],
                "restart": "unless-stopped",
                "read_only": True,
                "tmpfs": [TMPFS_APP],
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
            }
        )
    if fields.get("image") is None:
        fields.pop("image", None)
    return fields


def _check_pair_policy(c, n, i, platform_image, postgres_image):
    if set(c) - {"name", "services", "networks", "volumes", "secrets"} or set(n) - {
        "name",
        "services",
        "networks",
        "secrets",
    }:
        raise TopologyValidationError("COMPOSE_TOP_LEVEL_FIELD_FORBIDDEN")
    if c.get("volumes") not in ({"control_data": None}, {"control_data": {}}) or n.get(
        "volumes", {}
    ):
        raise TopologyValidationError("VOLUME_INVENTORY_MISMATCH")
    csec = {
        "control_postgres_password": "${EDITORIAL_CONTROL_POSTGRES_PASSWORD_FILE:?Set an ignored local control DB password file}",
        "profile_control_admin_dsn": "${EDITORIAL_PROFILE_CONTROL_DSN_FILE:?Set an ignored local control DB DSN file}",
    }
    nsec = {
        "postgres_password": "${EDITORIAL_POSTGRES_PASSWORD_FILE:?Set an ignored local password file}",
        "profile_control_dsn": f"${{EDITORIAL_INSTANCE_SECRET_ROOT:?Set a private per-instance secret root}}/{i}/profile_control_dsn",
        "editorial_database_url": "${EDITORIAL_DATABASE_URL_FILE:?Set an ignored local application database DSN file}",
        "editorial_internal_key": "${EDITORIAL_INTERNAL_KEY_FILE:?Set an ignored local owner key file}",
        "editorial_owner_user_id": "${EDITORIAL_OWNER_USER_ID_FILE:?Set an ignored local owner ID file}",
        "editorial_owner_organization_id": "${EDITORIAL_OWNER_ORGANIZATION_ID_FILE:?Set an ignored local organization ID file}",
    }
    for doc, expected in ((c, csec), (n, nsec)):
        if set(doc.get("secrets", {})) != set(expected):
            raise TopologyValidationError("SECRET_INVENTORY_MISMATCH")
        if any(doc["secrets"][k] != {"file": v} for k, v in expected.items()):
            raise TopologyValidationError("SECRET_DEFINITION_MISMATCH")
    root = _config_bind()
    mounts = {
        "profile-control-postgres": ["control_data:/var/lib/postgresql/data"],
        "postgres": [_mount_bind(i, "postgres", "/var/lib/postgresql/data")],
        "editorial-db-init": [
            root,
            *[
                _mount_bind(i, x, f"/srv/editorial/data/{x}")
                for x in ("state", "media", "logs", "hourly-articles")
            ],
        ],
        "profile-api": [
            root,
            *[
                _mount_bind(i, x, f"/srv/editorial/data/{x}")
                for x in ("state", "media", "logs", "hourly-articles")
            ],
        ],
    }
    secret_mounts = {
        "profile-control-postgres": ["control_postgres_password"],
        "profile-control-init": ["profile_control_admin_dsn"],
        "postgres": ["postgres_password"],
        "editorial-db-init": ["editorial_database_url"],
        "profile-api": [
            "profile_control_dsn",
            "editorial_database_url",
            "editorial_internal_key",
            "editorial_owner_user_id",
            "editorial_owner_organization_id",
        ],
    }
    for doc in (c, n):
        for name, svc in doc["services"].items():
            if svc.get("volumes", []) != mounts.get(name, []):
                raise TopologyValidationError("MOUNT_INVENTORY_MISMATCH")
            if svc.get("secrets", []) != secret_mounts.get(name, []):
                raise TopologyValidationError("SERVICE_SECRET_MOUNT_MISMATCH")
            temp = (
                [TMPFS_CONTROL]
                if name in {"platform-image-check", "profile-control-init"}
                else [TMPFS_APP]
                if name in {"editorial-db-init", "profile-api"}
                else []
            )
            if svc.get("tmpfs", []) != temp:
                raise TopologyValidationError("TMPFS_INVENTORY_MISMATCH")
            if "read_only" in svc and svc["read_only"] is not True:
                raise TopologyValidationError("READ_ONLY_POLICY_MISMATCH")
            if svc.get("cap_drop", []) != (["ALL"] if temp else []):
                raise TopologyValidationError("CAPABILITY_POLICY_MISMATCH")
            if svc.get("security_opt", []) != (["no-new-privileges:true"] if temp else []):
                raise TopologyValidationError("SECURITY_OPTION_POLICY_MISMATCH")
            if set(svc) - SERVICE_KEYS[name]:
                raise TopologyValidationError("SERVICE_FIELD_FORBIDDEN")
            if (
                svc.get("ports")
                or svc.get("privileged")
                or svc.get("cap_add")
                or svc.get("devices")
            ):
                raise TopologyValidationError("ELEVATED_CONTAINER_ACCESS_FORBIDDEN")
            if not isinstance(svc.get("image"), str) or not IMAGE_RE.fullmatch(svc["image"]):
                raise TopologyValidationError("IMAGE_REF_INVALID")
            wanted = (
                postgres_image
                if name in {"postgres", "profile-control-postgres"}
                else platform_image
            )
            if wanted is not None and svc["image"] != wanted:
                raise TopologyValidationError("IMAGE_REF_MISMATCH")
            if svc.get("network_mode") not in (
                {"none"} if name == "platform-image-check" else {None}
            ):
                raise TopologyValidationError("NETWORK_MODE_FORBIDDEN")
            expected_fields = _expected_fixed_service_fields(
                name, i, platform_image, postgres_image
            )
            if any(svc.get(key, object()) != value for key, value in expected_fields.items()):
                raise TopologyValidationError("SERVICE_VALUE_MISMATCH")


def validate_pair(
    control_yaml: str,
    news_yaml: str,
    *,
    instance_id: str,
    control_network_name: str,
    platform_image: str | None = None,
    postgres_image: str | None = None,
) -> dict[str, Any]:
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise TopologyValidationError("INSTANCE_ID_INVALID")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,62}", control_network_name):
        raise TopologyValidationError("CONTROL_NETWORK_NAME_INVALID")
    c, n = _load(control_yaml, "CONTROL"), _load(news_yaml, "NEWS")
    if c.get("name") != "editorial-profile-control":
        raise TopologyValidationError("CONTROL_PROJECT_NAME_MISMATCH")
    if n.get("name") != instance_id:
        raise TopologyValidationError("NEWS_PROJECT_NAME_MISMATCH")
    if set(c["services"]) != CONTROL_SERVICES:
        raise TopologyValidationError("CONTROL_SERVICE_INVENTORY_MISMATCH")
    if set(n["services"]) != NEWS_SERVICES:
        raise TopologyValidationError("NEWS_SERVICE_INVENTORY_MISMATCH")
    _check_pair_policy(c, n, instance_id, platform_image, postgres_image)
    if c["networks"] != {"control": {"name": control_network_name, "internal": True}}:
        raise TopologyValidationError("CONTROL_NETWORK_PRIVACY_MISMATCH")
    if n["networks"] != {
        "private": {"internal": True},
        "control": {"external": True, "name": control_network_name},
        "bff": {"name": f"editorial-api-{instance_id}", "internal": True},
    }:
        raise TopologyValidationError("NEWS_NETWORK_PRIVACY_MISMATCH")
    expected = {
        "platform-image-check": set(),
        "profile-control-postgres": {"control"},
        "profile-control-init": {"control"},
        "postgres": {"private"},
        "editorial-db-init": {"private"},
        "profile-api": {"private", "control", "bff"},
    }
    for doc in (c, n):
        for name, svc in doc["services"].items():
            if _nets(svc) != expected[name]:
                raise TopologyValidationError("SERVICE_MEMBERSHIP_MISMATCH")
    return {
        "status": "offline_topology_validated_runtime_unverified",
        "runtime_authorized": False,
        "projects": {
            "control": {
                "name": c["name"],
                "services": sorted(CONTROL_SERVICES),
                "internal_network": control_network_name,
                "members": ["profile-control-init", "profile-control-postgres"],
            },
            "news": {
                "name": n["name"],
                "services": sorted(NEWS_SERVICES),
                "external_control_network": control_network_name,
                "external_control_members": ["profile-api"],
            },
        },
        "published_ports": [],
        "docker_resources_created": False,
    }


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise TopologyValidationError("SNAPSHOT_RENDER_DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def _manifest_for_pair(
    artifacts, instance, platform, postgres, network, source_hashes, template_hashes, template_bytes
):
    validation = validate_pair(
        artifacts["control"],
        artifacts["news"],
        instance_id=instance,
        control_network_name=network,
        platform_image=platform,
        postgres_image=postgres,
    )
    profiles = {}
    for name in TEMPLATE_FILES:
        config = json.loads(template_bytes[name])
        if config.get("instance_id") == instance:
            profiles[name] = config
    if len(profiles) != 1:
        raise TopologyValidationError("SNAPSHOT_INSTANCE_TEMPLATE_MISMATCH")
    profile_config = next(iter(profiles.values()))
    canonical_profile = json.dumps(
        profile_config, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    manifest = {
        "schema_version": 1,
        "manifest_id": "news-control-plane-compose-pair-v1",
        "scope": "offline_render_validation_only_no_docker_create",
        "agent_version": "0.15.28",
        "instance_id": instance,
        "control_network_name": network,
        "profile_plan_revision": f"sha256:{sha(canonical_profile)}",
        "source_sha256": source_hashes,
        "profile_template_sha256": template_hashes,
        "synthetic_image_refs": {"platform": platform, "postgres": postgres},
        "rendered_artifacts": [
            {
                "id": name,
                "path": f"{name}.yaml",
                "encoding": "utf-8",
                "sha256": sha(content.encode("utf-8")),
            }
            for name, content in sorted(artifacts.items())
        ],
        "validation": validation,
    }
    manifest["manifest_sha256"] = sha(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    )
    return manifest


def _worker(root: Path, instance, platform, postgres, network):
    root = root.resolve(strict=True)
    expected_script = root / "multifunctional-platform/deployment/e8/news_compose_topology.py"
    if Path(__file__).resolve() != expected_script:
        raise TopologyValidationError("SNAPSHOT_SCRIPT_PATH_MISMATCH")
    prof = root / "multifunctional-platform/profiles"
    sys.path.insert(0, str(prof))
    try:
        import instance_plan
        import registry
        import validate_profiles
        import recipe_editorial_plan
        import recipe_task_contract
        import recept_http

        for mod in (
            instance_plan,
            registry,
            validate_profiles,
            recipe_editorial_plan,
            recipe_task_contract,
            recept_http,
        ):
            if not Path(mod.__file__).resolve().is_relative_to(root):
                raise TopologyValidationError("SNAPSHOT_IMPORT_ESCAPE")
        if not validate_profiles.SCHEMA_PATH.resolve().is_relative_to(root):
            raise TopologyValidationError("SNAPSHOT_SCHEMA_ESCAPE")
        templates = prof / "examples"
        cy = instance_plan.render_control_plane_compose(
            platform, postgres, control_network_name=network
        )
        ny = instance_plan.render_instance_compose(
            templates, instance, platform, postgres, control_network_name=network
        )
    finally:
        sys.path.remove(str(prof))
    source = {p: sha((PLATFORM_ROOT / p).read_bytes()) for p in SOURCE_PATHS}
    source.update({p: sha((REPO_ROOT / p).read_bytes()) for p in AGENT_PATHS})
    template_bytes = {p: (templates / p).read_bytes() for p in TEMPLATE_FILES}
    ph = {p: sha(data) for p, data in template_bytes.items()}
    manifest = _manifest_for_pair(
        {"control": cy, "news": ny},
        instance,
        platform,
        postgres,
        network,
        source,
        ph,
        template_bytes,
    )
    return {"artifacts": {"control": cy, "news": ny}, "manifest": manifest}


def render_and_validate_pair(
    profile_directory: Path,
    instance_id: str,
    platform_image: str,
    postgres_image: str,
    control_network_name: str,
):
    with tempfile.TemporaryDirectory(prefix="news-compose-snapshot-") as td:
        root = Path(td) / "repo"
        payload = {}
        for p in SOURCE_PATHS:
            payload[f"multifunctional-platform/{p}"] = (PLATFORM_ROOT / p).read_bytes()
        for p in AGENT_PATHS:
            payload[p] = (REPO_ROOT / p).read_bytes()
        for p in TEMPLATE_FILES:
            src = Path(profile_directory) / p
            if src.is_symlink() or not src.is_file():
                raise TopologyValidationError("CANONICAL_PROFILE_TEMPLATE_MISSING")
            payload[f"multifunctional-platform/profiles/examples/{p}"] = src.read_bytes()
        for rel, data in payload.items():
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
        script = root / "multifunctional-platform/deployment/e8/news_compose_topology.py"
        env = {
            k: os.environ[k]
            for k in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP")
            if k in os.environ
        }
        try:
            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(script),
                    "--snapshot-worker",
                    "--snapshot-root",
                    str(root),
                    "--instance-id",
                    instance_id,
                    "--platform-image",
                    platform_image,
                    "--postgres-image",
                    postgres_image,
                    "--control-network-name",
                    control_network_name,
                ],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except subprocess.TimeoutExpired as e:
            raise TopologyValidationError("SNAPSHOT_RENDER_TIMEOUT") from e
        if result.returncode:
            raise TopologyValidationError("SNAPSHOT_RENDER_NONZERO")
        try:
            doc = json.loads(result.stdout, object_pairs_hook=_unique_json_object)
            if not isinstance(doc, dict) or set(doc) != {"artifacts", "manifest"}:
                raise ValueError
            arts = doc["artifacts"]
            manifest = doc["manifest"]
            if (
                set(arts) != {"control", "news"}
                or not all(isinstance(v, str) for v in arts.values())
                or not isinstance(manifest, dict)
            ):
                raise ValueError
        except TopologyValidationError:
            raise
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
            raise TopologyValidationError("SNAPSHOT_RENDER_OUTPUT_INVALID") from e
        if set(manifest) != {
            "schema_version",
            "manifest_id",
            "scope",
            "agent_version",
            "instance_id",
            "control_network_name",
            "profile_plan_revision",
            "source_sha256",
            "profile_template_sha256",
            "synthetic_image_refs",
            "rendered_artifacts",
            "validation",
            "manifest_sha256",
        }:
            raise TopologyValidationError("SNAPSHOT_RENDER_MANIFEST_FIELDS_INVALID")
        expected = {p: sha(payload[f"multifunctional-platform/{p}"]) for p in SOURCE_PATHS}
        expected.update({p: sha(payload[p]) for p in AGENT_PATHS})
        if manifest.get("source_sha256") != expected:
            raise TopologyValidationError("SNAPSHOT_SOURCE_HASH_MISMATCH")
        expected_profiles = {
            p: sha(payload[f"multifunctional-platform/profiles/examples/{p}"])
            for p in TEMPLATE_FILES
        }
        if manifest.get("profile_template_sha256") != expected_profiles:
            raise TopologyValidationError("SNAPSHOT_PROFILE_HASH_MISMATCH")
        template_bytes = {
            p: payload[f"multifunctional-platform/profiles/examples/{p}"] for p in TEMPLATE_FILES
        }
        expected_manifest = _manifest_for_pair(
            arts,
            instance_id,
            platform_image,
            postgres_image,
            control_network_name,
            expected,
            expected_profiles,
            template_bytes,
        )
        if manifest != expected_manifest:
            raise TopologyValidationError("SNAPSHOT_RENDER_MANIFEST_MISMATCH")
        return arts, expected_manifest


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profiles-dir", type=Path, default=PROFILES_ROOT / "examples")
    p.add_argument("--instance-id", default="news-template")
    p.add_argument("--platform-image", default="sha256:" + "a" * 64)
    p.add_argument("--postgres-image", default="sha256:" + "b" * 64)
    p.add_argument("--control-network-name", default="editorial-profile-control")
    p.add_argument("--write-manifest", type=Path)
    p.add_argument("--output-dir", type=Path)
    p.add_argument("--snapshot-worker", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--snapshot-root", type=Path, help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    if a.snapshot_worker:
        if a.snapshot_root is None:
            raise TopologyValidationError("SNAPSHOT_ROOT_REQUIRED")
        out = _worker(
            a.snapshot_root,
            a.instance_id,
            a.platform_image,
            a.postgres_image,
            a.control_network_name,
        )
    else:
        arts, manifest = render_and_validate_pair(
            a.profiles_dir,
            a.instance_id,
            a.platform_image,
            a.postgres_image,
            a.control_network_name,
        )
        out = {"artifacts": arts, "manifest": manifest}
    encoded = (
        json.dumps(out if a.snapshot_worker else out["manifest"], ensure_ascii=False, indent=2)
        + "\n"
    )
    if not a.snapshot_worker and a.output_dir:
        a.output_dir.mkdir(parents=True, exist_ok=True)
        for name, data in out["artifacts"].items():
            (a.output_dir / f"{name}.yaml").write_text(data, encoding="utf-8", newline="\n")
        dest = a.write_manifest or a.output_dir / "manifest.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(encoded, encoding="utf-8", newline="\n")
    elif not a.snapshot_worker and a.write_manifest:
        a.write_manifest.parent.mkdir(parents=True, exist_ok=True)
        a.write_manifest.write_text(encoded, encoding="utf-8", newline="\n")
    sys.stdout.write(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
