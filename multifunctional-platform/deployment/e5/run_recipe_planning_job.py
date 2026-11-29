"""Launch exactly one S19/S20 job after a fail-closed host network preflight."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
from typing import Any, Callable


INSTANCE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
JOB_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
ROLE_BY_SERVICE = {
    "recipe-reserve-worker": "S19",
    "recipe-planner": "S20",
}
ROLE_IMAGE = "max-postiz-recipe-roles:0.15.28"
BASE_IMAGE_TAG = "max-postiz-editorial-e1:0.15.28"
BASE_IMAGE_ID = "sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971"
EXPECTED_TMPFS = ["/tmp:uid=10001,gid=10001,mode=1777,size=32m"]  # noqa: S108
NETWORK_PREFIX = "recipe-"
NETWORK_SUFFIX = "-recept"
COMPOSE_SHA256 = "d3793777edcabca536fe73281650663f3d7205b192de6e0d7d820bf73b128d9d"
DOCKERFILE_SHA256 = "7d530ba47d0e546c0dde423b58db4fc28592b7a277ae8499c8719a1f48690018"
SAFE_ERROR_CODES = {
    "DOCKER_NETWORK_COMMAND_FAILED", "DOCKER_NETWORK_INSPECT_INVALID",
    "DOCKER_CONTAINER_INSPECT_INVALID", "RECIPE_RECEPT_NETWORK_SCOPE_INVALID",
    "RECEPT_NETWORK_INSTANCE_MISMATCH", "RECIPE_RECEPT_API_ALIAS_INVALID",
    "RECIPE_RECEPT_API_NOT_HEALTHY",
}
SERVICE_CONFIG_KEYS = {
    "image", "restart", "read_only", "user", "init", "cap_drop", "security_opt",
    "ports", "command", "networks", "volumes", "secrets", "build", "tmpfs",
    "pull_policy", "entrypoint",
}


def _root() -> Path:
    return Path(__file__).resolve().parents[3]


def _service_networks(service: dict[str, Any]) -> set[str]:
    networks = service.get("networks")
    if isinstance(networks, dict):
        return set(networks)
    if isinstance(networks, list) and all(isinstance(item, str) for item in networks):
        return set(networks)
    raise ValueError("RECIPE_COMPOSE_SERVICE_NETWORK_INVALID")


def _canonical_file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _resolved_path(value: Any, base: Path) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError("RECIPE_COMPOSE_BUILD_SOURCE_INVALID")
    path = Path(value)
    return (path if path.is_absolute() else base / path).resolve()


def _role_source(role: str) -> tuple[str, str]:
    if role == "S19":
        return "s19_token", "s19_planning_journal"
    return "s20_token", "s20_planning_journal"


def _windows_acl_payload_is_private(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    owner = payload.get("owner_sid")
    current_user = payload.get("current_user_sid")
    rules = payload.get("rules")
    ancestors = payload.get("ancestors")
    if (not isinstance(owner, str) or not owner or owner != current_user
            or not isinstance(rules, list) or not rules
            or not isinstance(ancestors, list)):
        return False
    allowed_sids = {owner, "S-1-5-18", "S-1-5-32-544"}  # owner, SYSTEM, Administrators
    for rule in rules:
        if (not isinstance(rule, dict) or rule.get("sid") not in allowed_sids
                or rule.get("access") not in {"Allow", "Deny"}
                or not isinstance(rule.get("rights"), int)):
            return False
    if not any(rule.get("sid") == owner and rule.get("access") == "Allow"
               and rule.get("rights", 0) & 0x1F01FF == 0x1F01FF for rule in rules):
        return False
    directory_write_mask = 0x500D0156  # file writes, delete/ACL/owner changes, GENERIC_WRITE/ALL
    for directory in ancestors:
        if not isinstance(directory, dict) or not isinstance(directory.get("rules"), list):
            return False
        directory_owner = directory.get("owner_sid")
        if directory_owner not in allowed_sids:
            return False
        trusted = {directory_owner, "S-1-5-18", "S-1-5-32-544"}
        for rule in directory["rules"]:
            if (not isinstance(rule, dict) or not isinstance(rule.get("rights"), int)
                    or rule.get("access") not in {"Allow", "Deny"}):
                return False
            if (rule["access"] == "Allow" and rule.get("sid") not in trusted
                    and rule["rights"] & directory_write_mask):
                return False
    return True


def _windows_file_acl_is_private(path: Path) -> bool:
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        return False
    script = r"""
$ErrorActionPreference = 'Stop'
$acl = Get-Acl -LiteralPath $env:RECIPE_PRIVATE_PATH
$ownerSid = $acl.Owner
try { $ownerSid = ([System.Security.Principal.NTAccount]$acl.Owner).Translate([System.Security.Principal.SecurityIdentifier]).Value } catch {}
$currentSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$rules = @($acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]) | ForEach-Object {
  [pscustomobject]@{ sid=$_.IdentityReference.Value; access=$_.AccessControlType.ToString(); rights=[int]$_.FileSystemRights }
})
$ancestors = @()
$directory = [System.IO.Directory]::GetParent([System.IO.Path]::GetFullPath($env:RECIPE_PRIVATE_PATH))
while ($null -ne $directory) {
  $directoryAcl = Get-Acl -LiteralPath $directory.FullName
  $directoryOwner = $directoryAcl.Owner
  try { $directoryOwner = ([System.Security.Principal.NTAccount]$directoryAcl.Owner).Translate([System.Security.Principal.SecurityIdentifier]).Value } catch {}
  $directoryRules = @($directoryAcl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]) | ForEach-Object {
    [pscustomobject]@{ sid=$_.IdentityReference.Value; access=$_.AccessControlType.ToString(); rights=[int]$_.FileSystemRights }
  })
  $ancestors += [pscustomobject]@{ owner_sid=$directoryOwner; rules=$directoryRules }
  $directory = $directory.Parent
}
[pscustomobject]@{ owner_sid=$ownerSid; current_user_sid=$currentSid; rules=$rules; ancestors=$ancestors } | ConvertTo-Json -Depth 6 -Compress
"""
    try:
        result = subprocess.run(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", script],
            env={**os.environ, "RECIPE_PRIVATE_PATH": str(path)},
            capture_output=True, text=True, check=False, timeout=10,
        )
        if result.returncode:
            return False
        payload = json.loads(result.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return False
    if isinstance(payload, dict) and isinstance(payload.get("rules"), dict):
        payload["rules"] = [payload["rules"]]
    if isinstance(payload, dict) and isinstance(payload.get("ancestors"), dict):
        payload["ancestors"] = [payload["ancestors"]]
    if isinstance(payload, dict) and isinstance(payload.get("ancestors"), list):
        for ancestor in payload["ancestors"]:
            if isinstance(ancestor, dict) and isinstance(ancestor.get("rules"), dict):
                ancestor["rules"] = [ancestor["rules"]]
    return _windows_acl_payload_is_private(payload)


def _private_local_file(path: Any, root: Path, *, reason: str) -> Path:
    if not isinstance(path, str) or not path:
        raise ValueError(reason)
    candidate = Path(path).expanduser()
    if candidate.is_symlink():
        raise ValueError(reason)
    resolved = candidate.resolve()
    try:
        relative = resolved.relative_to(root.resolve())
        metadata = resolved.stat()
    except (OSError, ValueError):
        raise ValueError(reason) from None
    if not stat.S_ISREG(metadata.st_mode):
        raise ValueError(reason)
    if os.name != "nt" and metadata.st_mode & 0o077:
        raise ValueError(reason)
    if os.name == "nt" and not _windows_file_acl_is_private(resolved):
        raise ValueError(reason)
    try:
        ignored = subprocess.run(
            ["git", "check-ignore", "--quiet", "--no-index", "--", relative.as_posix()],
            cwd=root, capture_output=True, text=True, check=False, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError(reason) from None
    if ignored.returncode != 0:
        raise ValueError(reason)
    return resolved


def validate_compose_config(
    config: Any,
    instance_id: str,
    service_name: str,
    *,
    project_root: Path | None = None,
) -> str:
    """Bind the requested job to the pinned one-shot recipe overlay."""
    if not isinstance(instance_id, str) or not INSTANCE_ID.fullmatch(instance_id):
        raise ValueError("RECIPE_INSTANCE_ID_INVALID")
    if service_name not in ROLE_BY_SERVICE:
        raise ValueError("RECIPE_PLANNING_SERVICE_INVALID")
    if (not isinstance(config, dict)
            or set(config) - {"name", "services", "networks", "volumes", "secrets", "x-planner"}
            or config.get("name") != instance_id):
        raise ValueError("RECIPE_COMPOSE_CONFIG_INVALID")
    planner_extension = config.get("x-planner")
    expected_extension = {
        "image": ROLE_IMAGE,
        "pull_policy": "never",
        "build": {
            "context": "../..",
            "dockerfile": "multifunctional-platform/profiles/Dockerfile.recipe-roles",
            "network": "none",
            "args": {"EDITORIAL_BASE": BASE_IMAGE_TAG},
        },
        "init": True,
        "restart": "no",
        "user": "10001:10001",
        "read_only": True,
        "cap_drop": ["ALL"],
        "security_opt": ["no-new-privileges:true"],
        "tmpfs": EXPECTED_TMPFS,
        "networks": ["recept"],
    }
    if planner_extension is not None and planner_extension != expected_extension:
        raise ValueError("RECIPE_COMPOSE_EXTENSION_INVALID")
    services = config.get("services")
    if not isinstance(services, dict) or set(services) != set(ROLE_BY_SERVICE):
        raise ValueError("RECIPE_COMPOSE_SERVICE_SET_INVALID")
    networks = config.get("networks")
    recept = networks.get("recept") if isinstance(networks, dict) else None
    expected_network = f"{NETWORK_PREFIX}{instance_id}{NETWORK_SUFFIX}"
    if (not isinstance(recept, dict) or set(recept) - {"name", "external", "ipam"}
            or recept.get("name") != expected_network
            or recept.get("external") is not True
            or recept.get("ipam", {}) != {}):
        raise ValueError("RECIPE_RECEPT_NETWORK_INSTANCE_MISMATCH")

    root = (project_root or _root()).resolve()
    dockerfile_path = root / "multifunctional-platform" / "profiles" / "Dockerfile.recipe-roles"
    compose_path = root / "multifunctional-platform" / "profiles" / "compose.recipe-planning.yaml"
    if (_canonical_file_sha256(compose_path) != COMPOSE_SHA256
            or _canonical_file_sha256(dockerfile_path) != DOCKERFILE_SHA256):
        raise ValueError("RECIPE_COMPOSE_SOURCE_PIN_MISMATCH")
    volumes = config.get("volumes")
    secrets = config.get("secrets")
    if not isinstance(volumes, dict) or set(volumes) != {
            "s19_planning_journal", "s20_planning_journal"}:
        raise ValueError("RECIPE_PLANNING_VOLUME_SET_INVALID")
    expected_volume_names = {
        key: f"{instance_id}_{key}" for key in volumes
    }
    for key, expected_name in expected_volume_names.items():
        if (not isinstance(volumes[key], dict) or volumes[key].get("name") != expected_name
                or set(volumes[key]) - {"name", "external"}
                or volumes[key].get("external") is True):
            raise ValueError("RECIPE_PLANNING_VOLUME_SCOPE_INVALID")
    if not isinstance(secrets, dict) or set(secrets) != {"s19_token", "s20_token"}:
        raise ValueError("RECIPE_PLANNING_SECRET_SET_INVALID")
    secret_files = []
    for secret_id, secret in secrets.items():
        if (not isinstance(secret, dict) or set(secret) - {"file", "name"}
                or not isinstance(secret.get("file"), str)
                or secret.get("name", f"{instance_id}_{secret_id}")
                != f"{instance_id}_{secret_id}"):
            raise ValueError("RECIPE_PLANNING_SECRET_SOURCE_INVALID")
        secret_files.append(str(_private_local_file(
            secret.get("file"), root, reason="RECIPE_PLANNING_SECRET_SOURCE_INVALID",
        )))
    if len(set(secret_files)) != 2:
        raise ValueError("RECIPE_PLANNING_SECRET_SOURCE_INVALID")

    for name, role in ROLE_BY_SERVICE.items():
        token_source, journal_name = _role_source(role)
        service = services.get(name)
        if (not isinstance(service, dict) or service.get("image") != ROLE_IMAGE
                or set(service) - SERVICE_CONFIG_KEYS
                or service.get("restart") != "no" or service.get("read_only") is not True
                or service.get("user") != "10001:10001"
                or service.get("init") is not True
                or service.get("cap_drop") != ["ALL"]
                or service.get("cap_add") not in (None, [])
                or service.get("security_opt") != ["no-new-privileges:true"]
                or service.get("pull_policy") != "never"
                or service.get("tmpfs") != EXPECTED_TMPFS
                or service.get("ports") not in (None, [])
                or service.get("privileged") not in (None, False)
                or "network_mode" in service
                or service.get("devices") not in (None, [])):
            raise ValueError("RECIPE_PLANNING_SERVICE_CONTRACT_INVALID")
        if service.get("entrypoint") not in (None, []):
            raise ValueError("RECIPE_PLANNING_SERVICE_COMMAND_INVALID")
        command = service.get("command")
        if (not isinstance(command, list) or len(command) != 6
                or command[:2] != ["recipe_planning_worker", role]
                or command[-2:] != ["/run/secrets/token", "/var/lib/recipe-role/claims.sqlite"]):
            raise ValueError("RECIPE_PLANNING_SERVICE_COMMAND_INVALID")
        if (not isinstance(command[2], str) or not JOB_ID.fullmatch(command[2])
                or not isinstance(command[3], str) or not JOB_ID.fullmatch(command[3])):
            raise ValueError("RECIPE_PLANNING_SERVICE_COMMAND_INVALID")
        if _service_networks(service) != {"recept"}:
            raise ValueError("RECIPE_PLANNING_SERVICE_NETWORK_INVALID")
        service_volumes = service.get("volumes")
        if (not isinstance(service_volumes, list) or len(service_volumes) != 1
                or not isinstance(service_volumes[0], dict)
                or set(service_volumes[0]) - {"type", "source", "target", "volume"}
                or service_volumes[0].get("type") != "volume"
                or service_volumes[0].get("source") not in {
                    journal_name, expected_volume_names[journal_name],
                }
                or service_volumes[0].get("target") != "/var/lib/recipe-role"
                or service_volumes[0].get("volume", {}) != {}):
            raise ValueError("RECIPE_PLANNING_VOLUME_SCOPE_INVALID")
        service_secrets = service.get("secrets")
        if (not isinstance(service_secrets, list) or len(service_secrets) != 1
                or not isinstance(service_secrets[0], dict)
                or set(service_secrets[0]) != {"source", "target"}
                or service_secrets[0].get("source") != token_source
                or service_secrets[0].get("target") != "token"):
            raise ValueError("RECIPE_PLANNING_SECRET_SCOPE_INVALID")
        build = service.get("build")
        expected_dockerfile = dockerfile_path.resolve()
        if not isinstance(build, dict):
            raise ValueError("RECIPE_PLANNING_BUILD_NETWORK_INVALID")
        build_context = _resolved_path(build.get("context"), compose_path.parent)
        if (build.get("network") != "none" or build_context != root
                or _resolved_path(build.get("dockerfile"), build_context) != expected_dockerfile
                or set(build) - {"context", "dockerfile", "network", "args"}):
            raise ValueError("RECIPE_PLANNING_BUILD_NETWORK_INVALID")
        build_args = build.get("args")
        if not isinstance(build_args, dict) or build_args.get("EDITORIAL_BASE") is None:
            raise ValueError("RECIPE_EDITORIAL_BASE_INVALID")
        if set(build_args) != {"EDITORIAL_BASE"} or build_args["EDITORIAL_BASE"] != BASE_IMAGE_TAG:
            raise ValueError("RECIPE_EDITORIAL_BASE_INVALID")
        if service.get("environment") not in (None, [], {}):
            raise ValueError("RECIPE_PLANNING_SERVICE_CONTRACT_INVALID")
    return expected_network


def _safe_error(result: subprocess.CompletedProcess[str], fallback: str) -> str:
    candidate = (result.stderr or "").strip().splitlines()
    if candidate and candidate[-1] in SAFE_ERROR_CODES:
        return candidate[-1]
    return fallback


def main(argv: list[str] | None = None, *, runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance-id", required=True)
    parser.add_argument("--env-file", required=True, type=Path)
    parser.add_argument("service", choices=tuple(ROLE_BY_SERVICE))
    args = parser.parse_args(argv)

    if not INSTANCE_ID.fullmatch(args.instance_id):
        print("RECIPE_INSTANCE_ID_INVALID", file=sys.stderr)
        return 2
    root = _root()
    try:
        env_file = _private_local_file(
            str(args.env_file.expanduser()), root, reason="RECIPE_PRIVATE_ENV_FILE_INVALID",
        )
    except ValueError:
        print("RECIPE_PRIVATE_ENV_FILE_INVALID", file=sys.stderr)
        return 2

    compose_file = root / "multifunctional-platform" / "profiles" / "compose.recipe-planning.yaml"
    compose = ["docker", "compose", "--env-file", str(env_file), "--project-name",
               args.instance_id, "-f", str(compose_file)]
    try:
        configured = runner(
            [*compose, "config", "--format", "json"], cwd=root,
            capture_output=True, text=True, check=False, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        print("RECIPE_COMPOSE_CONFIG_FAILED", file=sys.stderr)
        return 2
    if configured.returncode:
        print(_safe_error(configured, "RECIPE_COMPOSE_CONFIG_FAILED"), file=sys.stderr)
        return 2
    try:
        config = json.loads(configured.stdout)
        network_name = validate_compose_config(
            config, args.instance_id, args.service, project_root=root,
        )
    except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError, AttributeError) as exc:
        reason = str(exc) if str(exc).isupper() and re.fullmatch(r"[A-Z0-9_]{1,96}", str(exc)) else "RECIPE_COMPOSE_CONFIG_INVALID"
        print(reason, file=sys.stderr)
        return 2

    try:
        base_image = runner(
            ["docker", "image", "inspect", "--format", "{{.Id}}", BASE_IMAGE_TAG],
            cwd=root, capture_output=True, text=True, check=False, timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        print("RECIPE_EDITORIAL_BASE_UNAVAILABLE", file=sys.stderr)
        return 2
    if base_image.returncode or base_image.stdout.strip() != BASE_IMAGE_ID:
        print("RECIPE_EDITORIAL_BASE_ID_MISMATCH", file=sys.stderr)
        return 2

    guard = Path(__file__).with_name("ensure_recipe_recept_network.py")
    guard_env = os.environ.copy()
    guard_env["RECEPT_NETWORK"] = network_name
    try:
        checked = runner(
            [sys.executable, str(guard), args.instance_id, "--require-api-peers"],
            cwd=root, env=guard_env, capture_output=True, text=True,
            check=False, timeout=90,
        )
    except (OSError, subprocess.TimeoutExpired):
        print("RECIPE_RECEPT_PREFLIGHT_FAILED", file=sys.stderr)
        return 2
    if checked.returncode:
        print(_safe_error(checked, "RECIPE_RECEPT_PREFLIGHT_FAILED"), file=sys.stderr)
        return 2

    command = [*compose, "run", "--build", "--rm", "--no-deps", args.service]
    try:
        completed = runner(command, cwd=root, check=False)
    except (OSError, subprocess.TimeoutExpired):
        print("RECIPE_PLANNING_JOB_LAUNCH_FAILED", file=sys.stderr)
        return 2
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
