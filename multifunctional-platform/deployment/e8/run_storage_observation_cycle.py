"""Run one D11 observation through the fixed one-shot Compose roles."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import time
import uuid


_SHA = re.compile(r"[0-9a-f]{64}")
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")
_ROLES = ("suspend", "pins", "volume-preflight", "classes", "readiness", "support", "publish")
_DIRS = ("ADMISSION_DIR", "MEASUREMENT_INPUTS", "MEASUREMENT_KEYS", "ISSUER_INPUTS", "ISSUER_KEYS",
         "ISSUER_ARCHIVE", "EVIDENCE_DIR", "PUBLISHER_KEYS", "DATA_VIEW", "PINS_DIR", "PINS_TRUST_DIR")
_PINS = ("policy", "tables", "readiness", "plan", "backup", "restore", "boundary")
_HOST_DOCKER_HELPER = "/usr/local/libexec/max-postiz-storage-docker-stat"
_HOST_DOCKER_CONFIG = "/etc/max-postiz/storage-observer/docker-host.json"
_HOST_DOCKER_RECEIPT_SCHEMA = "storage-host-docker-receipt-v1"
_HOST_TRANSIENT_ERRORS = frozenset({
    "STORAGE_HOST_SCAN_CHANGED",
    "STORAGE_HOST_SCAN_LIMIT",
    "STORAGE_HOST_SCAN_ENTRY_LIMIT",
    "STORAGE_HOST_SCAN_DEADLINE",
    "STORAGE_HOST_SCAN_DEPTH_LIMIT",
})
_ROLE_TRANSIENT_ERRORS = {
    "classes": {"STORAGE_CLASS_BUDGET_EXPIRED"},
    "support": {"STORAGE_SUPPORT_BUSY"},
    "publish": {"STORAGE_COMPONENT_SCAN_LIMIT", "STORAGE_PUBLISH_BUSY", "STORAGE_PUBLISH_GENERATION_CHANGED"},
    "volume-preflight": {"STORAGE_PUBLISH_BUSY", "STORAGE_PUBLISH_GENERATION_CHANGED"},
    "suspend": {"STORAGE_PUBLISH_GENERATION_CHANGED"},
}
_TRANSIENT_OBSERVATION_ERRORS = (
    _HOST_TRANSIENT_ERRORS | frozenset().union(*_ROLE_TRANSIENT_ERRORS.values())
    | {"STORAGE_CYCLE_DOCKER_HOST_TIMEOUT"}
)
_CYCLE_ERRORS = (OSError, ValueError, TypeError, KeyError, RuntimeError, subprocess.SubprocessError)
_PUBLISH_DIAGNOSTIC_CODES = {
    b"STORAGE_COMPONENT_SCAN_LIMIT", b"STORAGE_PUBLISH_BUSY", b"STORAGE_PUBLISH_FAILED",
    b"STORAGE_PUBLISH_GENERATION_CHANGED", b"STORAGE_PUBLISH_HARD_CAPACITY_FLOOR",
    b"STORAGE_PUBLISH_INPUT_DIR_CHANGED", b"STORAGE_PUBLISH_INVALIDATION_FAILED",
    b"STORAGE_PUBLISH_OUTPUT_WRITE_FAILED", b"STORAGE_PUBLISH_VOLUME_SCOPE_MISMATCH",
}


def _canonical_json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _failure_code(completed) -> str | None:
    if completed.returncode != 2 or completed.stdout:
        return None
    message = completed.stderr.strip()
    if re.fullmatch(rb"STORAGE_[A-Z0-9_]{1,100}", message):
        return message.decode("ascii")
    return None


def _publish_failure_diagnostic(completed) -> dict:
    stderr = completed.stderr
    lines = stderr.splitlines() if len(stderr) <= 8192 else []
    codes = [line.strip() for line in lines if line.strip() in _PUBLISH_DIAGNOSTIC_CODES]
    return {"event": "storage_publish_child_failure", "exit_code": completed.returncode,
            "stdout_present": bool(completed.stdout), "stderr_bytes": len(stderr),
            "unverified_child_code": codes[0].decode("ascii") if len(codes) == 1 else None}


def _unique_pairs(pairs: list[tuple]) -> dict:
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("STORAGE_CYCLE_CONFIG_DUPLICATE_KEY")
        value[key] = item
    return value


def _read_bounded_regular(path: Path, maximum: int) -> bytes:
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
             | getattr(os, "O_CLOEXEC", 0))
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "rb") as stream:
        metadata = os.fstat(stream.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > maximum:
            raise ValueError("STORAGE_CYCLE_CONFIG_INVALID")
        payload = stream.read(maximum + 1)
    if len(payload) > maximum or len(payload) != metadata.st_size:
        raise ValueError("STORAGE_CYCLE_CONFIG_INVALID")
    return payload


def _read_ready_token(admission_dir: Path) -> str:
    try:
        ready = _read_bounded_regular(admission_dir / "snapshot.ready.json", 4096)
    except FileNotFoundError:
        return "absent"
    return hashlib.sha256(ready).hexdigest()


def _load_host_docker_config(measurement_inputs: Path) -> tuple[bytes, dict | None]:
    raw = _read_bounded_regular(measurement_inputs / "collector.json", 1_048_576)
    try:
        config = json.loads(raw, object_pairs_hook=_unique_pairs)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("STORAGE_CYCLE_CONFIG_INVALID") from exc
    base = {"schema", "observer_id", "observer_version", "postgres", "components",
            "max_entries", "budget_seconds", "policy_key_id", "support_key_id", "observer_key_id"}
    if not isinstance(config, dict):
        raise ValueError("STORAGE_CYCLE_CONFIG_INVALID")
    if config.get("schema") == "storage-collector-config-v1":
        if set(config) != base:
            raise ValueError("STORAGE_CYCLE_CONFIG_INVALID")
        return raw, None
    if config.get("schema") != "storage-collector-config-v2" or set(config) != base | {"host_docker_receipt", "volume_aliases"}:
        raise ValueError("STORAGE_CYCLE_CONFIG_INVALID")
    host = config["host_docker_receipt"]
    if (not isinstance(host, dict) or set(host) != {"schema", "helper_config", "helper_config_sha256"}
            or host["schema"] != "storage-host-docker-observer-config-v1"
            or not isinstance(host["helper_config"], dict)
            or not isinstance(host["helper_config_sha256"], str)
            or not _SHA.fullmatch(host["helper_config_sha256"])
            or hashlib.sha256(_canonical_json(host["helper_config"])).hexdigest() != host["helper_config_sha256"]
            or host["helper_config"].get("schema") not in {
                "storage-host-docker-config-v1", "storage-host-docker-config-v2", "storage-host-docker-config-v3"}
            or host["helper_config"].get("instance_id") != "news-ru-production-vm113"
            or host["helper_config"].get("profile") != "news"
            or host["helper_config"].get("component_id") != "docker"
            or host["helper_config"].get("expected_device") != {"major": 8, "minor": 16}
            or not isinstance(host["helper_config"].get("volume_id"), str)):
        raise ValueError("STORAGE_CYCLE_DOCKER_HOST_CONFIG_INVALID")
    aliases = config["volume_aliases"]
    component_volumes = config["components"].get("volumes") if isinstance(config["components"], dict) else None
    if (not isinstance(aliases, list) or not isinstance(component_volumes, list) or not aliases
            or any(not isinstance(row, dict) or set(row) != {"volume_id", "mount_path", "mount_root", "device", "consumers"}
                   for row in component_volumes)
            or {row.get("volume_id") for row in aliases if isinstance(row, dict)}
            != {row["volume_id"] for row in component_volumes}):
        raise ValueError("STORAGE_CYCLE_VOLUME_ALIASES_INVALID")
    seen_ids, seen_paths = set(), set()
    expected_observer = {"mount_path", "mount_root", "device", "consumers"}
    for alias in aliases:
        observer = alias.get("observer") if isinstance(alias, dict) else None
        if (not isinstance(alias, dict) or set(alias) != {"volume_id", "filesystem_uuid", "policy_mount_path", "observer"}
                or not isinstance(alias["volume_id"], str) or not _ID.fullmatch(alias["volume_id"])
                or not isinstance(alias["filesystem_uuid"], str)
                or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", alias["filesystem_uuid"])
                or not isinstance(alias["policy_mount_path"], str) or not alias["policy_mount_path"].startswith("/")
                or ".." in alias["policy_mount_path"].split("/")
                or not isinstance(observer, dict) or set(observer) != expected_observer
                or alias["volume_id"] in seen_ids or alias["policy_mount_path"] in seen_paths):
            raise ValueError("STORAGE_CYCLE_VOLUME_ALIASES_INVALID")
        layout_target = next((row for row in component_volumes if row["volume_id"] == alias["volume_id"]), None)
        if (layout_target is None
                or any(observer[field] != layout_target.get(field) for field in expected_observer)):
            raise ValueError("STORAGE_CYCLE_VOLUME_ALIAS_MISMATCH")
        seen_ids.add(alias["volume_id"])
        seen_paths.add(alias["policy_mount_path"])
    if not any(row["volume_id"] == host["helper_config"]["volume_id"]
               and row["policy_mount_path"] == "/srv/editorial-containers" for row in aliases):
        raise ValueError("STORAGE_CYCLE_DOCKER_VOLUME_ALIAS_MISMATCH")
    return raw, host


def _measure_host_docker(*, policy_sha256: str, collector_config_sha256: str,
                         image_digest: str, nonce: str) -> bytes:
    args = ["/usr/bin/sudo", "-n", _HOST_DOCKER_HELPER, "--config", _HOST_DOCKER_CONFIG,
            "--policy-sha256", policy_sha256, "--collector-config-sha256", collector_config_sha256,
            "--image-digest", image_digest, "--nonce", nonce]
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"}
    deadline = time.monotonic() + 120
    try:
        for attempt in range(2):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError("STORAGE_CYCLE_DOCKER_HOST_TIMEOUT")
            completed = subprocess.run(args, capture_output=True, timeout=remaining, env=env)
            if attempt or _failure_code(completed) != "STORAGE_HOST_SCAN_CHANGED":
                break
    except subprocess.TimeoutExpired as exc:
        raise ValueError("STORAGE_CYCLE_DOCKER_HOST_TIMEOUT") from exc
    if completed.returncode != 0 or len(completed.stdout) > 65_536:
        code = _failure_code(completed)
        if code and code.startswith("STORAGE_HOST_"):
            raise ValueError(code)
        raise ValueError("STORAGE_CYCLE_DOCKER_HOST_FAILED")
    return completed.stdout


def _atomic_stage(path: Path, payload: bytes) -> str:
    staging = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".d11-", delete=False) as stream:
            staging = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(staging, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if staging is not None:
            staging.unlink(missing_ok=True)
    return hashlib.sha256(payload).hexdigest()


def run_stages(run_role, stage_file, *, load_pins, image: str,
               load_host_docker_config=None, measure_host_docker=None) -> dict:
    """Keep the last publication only across an explicitly temporary failure."""
    preflight_policy_pin = None

    def volume_preflight(policy_pin):
        nonlocal preflight_policy_pin
        preflight_policy_pin = policy_pin
        _run_volume_preflight(run_role, policy_pin, image)

    try:
        return _refresh_snapshot(
            run_role, stage_file, load_pins=load_pins, image=image,
            load_host_docker_config=load_host_docker_config, measure_host_docker=measure_host_docker,
            volume_preflight=volume_preflight,
        )
    except _CYCLE_ERRORS as exc:
        # Consumers still verify the previous publication and enforce its signed expiry.
        if not _is_transient(exc):
            _invalidate_failed_cycle(run_role)
        elif preflight_policy_pin is not None and str(exc) != "STORAGE_PUBLISH_GENERATION_CHANGED":
            # Space or a mount may have changed during a failed scan.
            try:
                _run_volume_preflight(run_role, preflight_policy_pin, image)
            except _CYCLE_ERRORS as confirmation:
                if not _is_transient(confirmation):
                    _invalidate_failed_cycle(run_role)
                    raise
        raise


def _is_transient(error: Exception) -> bool:
    return isinstance(error, ValueError) and str(error) in _TRANSIENT_OBSERVATION_ERRORS


def _invalidate_failed_cycle(run_role) -> None:
    try:
        run_role("suspend")
    except _CYCLE_ERRORS as suspend_error:
        if (not isinstance(suspend_error, ValueError)
                or str(suspend_error) != "STORAGE_PUBLISH_GENERATION_CHANGED"):
            raise ValueError("STORAGE_CYCLE_INVALIDATION_FAILED") from suspend_error


def _run_volume_preflight(run_role, policy_pin: str, image: str) -> None:
    preflight = json.loads(run_role(
        "volume-preflight", "--inputs", "/run/admission", "--evidence", "/run/preflight",
        "--keys", "/run/keys", "--policy-pin", policy_pin, "--image-digest", image,
        "--preflight-volumes",
    ))
    if (not isinstance(preflight, dict) or set(preflight) != {"volumes_checked"}
            or preflight["volumes_checked"] is not True):
        raise ValueError("STORAGE_CYCLE_VOLUME_PREFLIGHT_OUTPUT_INVALID")


def _refresh_snapshot(run_role, stage_file, *, load_pins, image: str,
                      load_host_docker_config, measure_host_docker, volume_preflight) -> dict:
    verified = load_pins()
    pins = verified["pins"]
    policy_pin = pins["policy"]
    host_docker = None
    host_receipt_name = None
    host_receipt_pin = None
    collector_config_pin = None
    if load_host_docker_config is not None:
        collector_config_bytes, host_docker = load_host_docker_config()
        if host_docker is not None:
            if measure_host_docker is None or not isinstance(collector_config_bytes, bytes):
                raise ValueError("STORAGE_CYCLE_DOCKER_HOST_CONFIG_INVALID")
            volume_preflight(policy_pin)
            collector_config_pin = hashlib.sha256(collector_config_bytes).hexdigest()
            stage_file("collector", collector_config_bytes)
            nonce = secrets.token_hex(32)
            receipt_bytes = measure_host_docker(
                policy_sha256=policy_pin, collector_config_sha256=collector_config_pin,
                image_digest=image, nonce=nonce,
            )
            try:
                receipt = json.loads(receipt_bytes)
            except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
                raise ValueError("STORAGE_CYCLE_DOCKER_HOST_RECEIPT_INVALID") from exc
            if (not isinstance(receipt_bytes, bytes) or not isinstance(receipt, dict)
                    or _canonical_json(receipt) != receipt_bytes
                    or receipt.get("schema") != (
                        host_docker["helper_config"]["schema"].replace("-config-", "-receipt-")
                        if host_docker["helper_config"]["schema"] in {"storage-host-docker-config-v2", "storage-host-docker-config-v3"}
                        else _HOST_DOCKER_RECEIPT_SCHEMA
                    )
                    or receipt.get("nonce") != nonce):
                raise ValueError("STORAGE_CYCLE_DOCKER_HOST_RECEIPT_INVALID")
            host_receipt_name = f"host-docker-{nonce}.json"
            host_receipt_pin = stage_file("docker-host", receipt_bytes, name=host_receipt_name)
    shared = ("--inputs", "/run/measurement", "--keys", "/run/keys",
              "--policy-pin", policy_pin, "--policy-key-id", verified["policy_key_id"])
    classes = run_role("classes", *shared, "--tables-pin", pins["tables"])
    classes_pin = stage_file("classes", classes)
    application = run_role("readiness", *shared, "--classes-pin", classes_pin, "--readiness-plan-pin", pins["readiness"])
    application_pin = stage_file("application", application)
    support_args = ["--inputs", "/run/issuer-inputs", "--keys", "/run/keys", "--archive", "/run/archive",
                    "--output", "/run/evidence", "--policy-pin", policy_pin, "--plan-pin", pins["plan"],
                    "--application-pin", application_pin, "--backup-pin", pins["backup"], "--restore-pin", pins["restore"],
                    "--boundary-pin", pins["boundary"]]
    if host_docker is not None:
        support_args.extend(("--collector-config-pin", collector_config_pin,
                             "--image-digest", image,
                             "--docker-receipt-name", host_receipt_name,
                             "--docker-receipt-pin", host_receipt_pin,
                             "--docker-receipt-nonce", nonce))
    support = run_role("support", *support_args)
    support_pin = support.decode("ascii").strip()
    if not _SHA.fullmatch(support_pin):
        raise ValueError("STORAGE_CYCLE_SUPPORT_OUTPUT_INVALID")
    if load_pins() != verified:
        raise ValueError("STORAGE_CYCLE_MANIFEST_CHANGED")
    response = json.loads(run_role(
        "publish", "--inputs", "/run/admission", "--evidence", "/run/evidence", "--keys", "/run/keys",
        "--policy-pin", policy_pin, "--image-digest", image, "--boundary-pin", pins["boundary"],
        "--support-pin", support_pin,
    ))
    if (not isinstance(response, dict) or set(response) != {"snapshot_id", "published"}
            or response["published"] is not True or not isinstance(response["snapshot_id"], str)
            or not re.fullmatch(r"obs-[0-9a-f]{64}", response["snapshot_id"])):
        raise ValueError("STORAGE_CYCLE_PUBLISH_OUTPUT_INVALID")
    return response


def _validate_sequence(state: object) -> None:
    if (not isinstance(state, dict) or set(state) != {"sequence", "manifest_sha256"}
            or type(state["sequence"]) is not int or state["sequence"] < 1
            or not isinstance(state["manifest_sha256"], str) or not _SHA.fullmatch(state["manifest_sha256"])):
        raise ValueError("STORAGE_CYCLE_MANIFEST_SEQUENCE_INVALID")


def _check_sequence(state: dict, previous: dict | None) -> None:
    _validate_sequence(state)
    if previous is not None:
        _validate_sequence(previous)
        if state["sequence"] < previous["sequence"] or (
                state["sequence"] == previous["sequence"] and state != previous):
            raise ValueError("STORAGE_CYCLE_MANIFEST_ROLLBACK")


def _adopt_verified_pins(output: bytes, state_path: Path) -> dict:
    verified = json.loads(output)
    if (not isinstance(verified, dict) or set(verified) != {"sequence", "manifest_sha256", "pins", "policy_key_id"}
            or not isinstance(verified["pins"], dict) or set(verified["pins"]) != set(_PINS)
            or any(not isinstance(value, str) or not _SHA.fullmatch(value) for value in verified["pins"].values())
            or not isinstance(verified["policy_key_id"], str) or not _ID.fullmatch(verified["policy_key_id"])):
        raise ValueError("STORAGE_CYCLE_MANIFEST_OUTPUT_INVALID")
    state = {key: verified[key] for key in ("sequence", "manifest_sha256")}
    previous = None
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    try:
        descriptor = os.open(state_path, flags)
    except FileNotFoundError:
        pass
    else:
        with os.fdopen(descriptor, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("STORAGE_CYCLE_MANIFEST_SEQUENCE_INVALID")
            raw = stream.read(1025)
        if len(raw) > 1024:
            raise ValueError("STORAGE_CYCLE_MANIFEST_SEQUENCE_INVALID")
        previous = json.loads(raw)
        _validate_sequence(previous)
    _check_sequence(state, previous)
    if state != previous:
        _atomic_stage(state_path, json.dumps(state, sort_keys=True).encode())
    return verified


def _verify_environment(env: dict) -> dict[str, Path]:
    directories = {name: Path(env["STORAGE_" + name]) for name in _DIRS}
    for path in directories.values():
        if (not path.is_absolute() or path.resolve(strict=True) != path or not path.is_dir()
                or any(char in str(path) for char in (":", "\n", "\r", "\t")) or path == Path("/")):
            raise ValueError("STORAGE_CYCLE_DIRECTORY_INVALID")
    if any(left.is_relative_to(right) for key, left in directories.items()
           for other, right in directories.items() if key != other):
        raise ValueError("STORAGE_CYCLE_DIRECTORY_SCOPE_INVALID")
    target = env["STORAGE_DATA_VIEW_TARGET"]
    if not re.fullmatch(r"/srv/[A-Za-z0-9_-]+", target):
        raise ValueError("STORAGE_CYCLE_DATA_TARGET_INVALID")
    user = env["STORAGE_OBSERVER_UID_GID"]
    if user != f"{os.geteuid()}:{os.getegid()}" or os.geteuid() == 0:
        raise ValueError("STORAGE_CYCLE_UID_INVALID")
    return directories


def _cycle_networks(env: dict) -> tuple[list[str], bool]:
    networks = [env["STORAGE_POSTGRES_NETWORK"], env["STORAGE_HEALTH_NETWORK"]]
    additional = [env.get("STORAGE_CONTROL_POSTGRES_NETWORK"), env.get("STORAGE_POSTIZ_POSTGRES_NETWORK")]
    multicluster = any(name is not None for name in additional)
    if multicluster:
        if not all(additional):
            raise ValueError("STORAGE_CYCLE_NETWORK_SCOPE_INVALID")
        networks.extend(additional)
    if len(set(networks)) != len(networks) or any(not _NAME.fullmatch(name) for name in networks):
        raise ValueError("STORAGE_CYCLE_NETWORK_SCOPE_INVALID")
    return networks, multicluster


def main() -> int:
    if not sys.platform.startswith("linux"):
        print("STORAGE_CYCLE_LINUX_REQUIRED", file=sys.stderr)
        return 2
    import fcntl

    env = dict(os.environ)
    try:
        dirs = _verify_environment(env)
        project = env["STORAGE_OBSERVATION_PROJECT"]
        image = env["STORAGE_OBSERVER_IMAGE"]
        key_id = env["STORAGE_PINS_KEY_ID"]
        instance = env["STORAGE_OBSERVATION_INSTANCE"]
        profile = env["STORAGE_OBSERVATION_PROFILE"]
        if (not _NAME.fullmatch(project) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image)
                or not _ID.fullmatch(key_id) or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance)
                or profile not in {"news", "recipes", "finance", "trend_media", "science_legacy"}):
            raise ValueError("STORAGE_CYCLE_SCOPE_INVALID")
        networks, multicluster = _cycle_networks(env)
        for network in networks:
            result = subprocess.run(["docker", "network", "inspect", network], capture_output=True, check=True, timeout=10)
            rows = json.loads(result.stdout)
            if len(rows) != 1 or rows[0]["Name"] != network or rows[0]["Internal"] is not True or rows[0]["Driver"] != "bridge":
                raise ValueError("STORAGE_CYCLE_NETWORK_SCOPE_INVALID")
        compose = Path(__file__).resolve().parents[2] / "profiles" / "compose.storage-observer.yaml"
        base = ["docker", "compose", "--ansi", "never", "--progress", "quiet",
                "--project-name", project, "--file", str(compose)]
        if multicluster:
            base.extend(("--file", str(compose.with_name("compose.storage-observer.multicluster.yaml"))))
        if key_id == "news-storage-verifier":
            if (instance, profile) != ("news-ru-production-vm113", "news"):
                raise ValueError("STORAGE_DELEGATION_SCOPE_INVALID")
            base.extend(("--file", str(compose.with_name("compose.storage-news-renewal.yaml"))))
        base.extend(("--profile", "storage-observation"))
        suspend_base = base.copy()
        invocation = uuid.uuid4().hex[:12]

        def run_role(role, *args):
            if role not in _ROLES:
                raise ValueError("STORAGE_CYCLE_ROLE_INVALID")
            service = f"storage-observation-{role}"
            name = f"{project}-d11-{invocation}-{role}"
            compose_args = suspend_base if role == "suspend" else base
            if role == "suspend":
                if _read_ready_token(dirs["ADMISSION_DIR"]) != expected_ready:
                    raise ValueError("STORAGE_PUBLISH_GENERATION_CHANGED")
                args = ("--inputs", "/run/admission", "--suspend", "--expected-ready", expected_ready)
            elif role in {"volume-preflight", "publish"}:
                args = (*args, "--expected-ready", expected_ready)
            try:
                completed = subprocess.run([*compose_args, "run", "--name", name, "--rm", "--no-deps", "-T", service, *args],
                                           capture_output=True, timeout=45 if role == "volume-preflight" else 300)
            except subprocess.TimeoutExpired:
                inspected = subprocess.run(["docker", "container", "inspect", name], capture_output=True, timeout=10)
                if inspected.returncode == 0:
                    [container] = json.loads(inspected.stdout)
                    labels = container["Config"]["Labels"]
                    if (container["Name"] != "/" + name or labels.get("com.docker.compose.project") != project
                            or labels.get("com.docker.compose.service") != service
                            or not re.fullmatch(r"[a-f0-9]{64}", container["Id"])):
                        raise ValueError("STORAGE_CYCLE_TIMEOUT_OWNER_UNVERIFIED") from None
                    removed = subprocess.run(["docker", "rm", "-f", container["Id"]], capture_output=True, timeout=15)
                    if removed.returncode:
                        raise ValueError("STORAGE_CYCLE_TIMEOUT_CLEANUP_UNVERIFIED") from None
                raise ValueError("STORAGE_CYCLE_EXECUTION_UNKNOWN") from None
            if completed.returncode or len(completed.stdout) > 1024 * 1024:
                code = _failure_code(completed)
                if code is not None and (code not in _TRANSIENT_OBSERVATION_ERRORS
                                         or code in _ROLE_TRANSIENT_ERRORS.get(role, ())):
                    raise ValueError(code)
                if role == "publish":
                    # Keep the original denial. Compose can wrap the child's stderr.
                    print(json.dumps(_publish_failure_diagnostic(completed), sort_keys=True), file=sys.stderr)
                raise ValueError("STORAGE_CYCLE_" + role.upper() + "_FAILED")
            return completed.stdout

        def stage_file(kind, payload, *, name=None):
            value = json.loads(payload)
            if not isinstance(value, dict):
                raise ValueError("STORAGE_CYCLE_STAGE_OUTPUT_INVALID")
            if kind == "classes":
                path = dirs["MEASUREMENT_INPUTS"] / "class-metrics.json"
            elif kind == "application":
                path = dirs["ISSUER_INPUTS"] / "application.json"
            elif kind == "collector":
                path = dirs["ISSUER_INPUTS"] / "collector.json"
            elif kind == "docker-host" and isinstance(name, str) and re.fullmatch(r"host-docker-[0-9a-f]{64}\.json", name):
                path = dirs["ISSUER_INPUTS"] / name
            else:
                raise ValueError("STORAGE_CYCLE_STAGE_OUTPUT_INVALID")
            return _atomic_stage(path, payload)

        def load_pins():
            output = run_role("pins", "--inputs", "/run/pins", "--trust", "/run/pins-trust", "--key-id", key_id,
                              "--policy", "/run/policy", "--project", project, "--instance", instance,
                              "--profile", profile, "--image", image)
            return _adopt_verified_pins(output, dirs["ADMISSION_DIR"] / "cycle-pins-state.json")

        def load_host_docker_config():
            collector, host_docker = _load_host_docker_config(dirs["MEASUREMENT_INPUTS"])
            if host_docker is not None and (instance, profile) == ("news-ru-production-vm113", "news"):
                base.extend(("--file", str(compose.with_name("compose.storage-observer.vm113.yaml"))))
            return collector, host_docker

        flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        with os.fdopen(os.open(dirs["ADMISSION_DIR"] / ".observation-cycle.lock", flags, 0o600), "rb+") as lock:
            if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
                raise ValueError("STORAGE_CYCLE_LOCK_INVALID")
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("STORAGE_CYCLE_BUSY") from None
            expected_ready = _read_ready_token(dirs["ADMISSION_DIR"])
            result = run_stages(
                run_role, stage_file, load_pins=load_pins, image=image,
                load_host_docker_config=load_host_docker_config,
                measure_host_docker=_measure_host_docker,
            )
    except _CYCLE_ERRORS as exc:
        message = str(exc)
        print(message if re.fullmatch(r"STORAGE_[A-Z0-9_]+", message) else "STORAGE_CYCLE_FAILED", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
