"""Run one D11 observation through the fixed one-shot Compose roles."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import uuid


_SHA = re.compile(r"[0-9a-f]{64}")
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")
_ROLES = ("suspend", "pins", "classes", "readiness", "support", "publish")
_DIRS = ("ADMISSION_DIR", "MEASUREMENT_INPUTS", "MEASUREMENT_KEYS", "ISSUER_INPUTS", "ISSUER_KEYS",
         "ISSUER_ARCHIVE", "EVIDENCE_DIR", "PUBLISHER_KEYS", "DATA_VIEW", "PINS_DIR", "PINS_TRUST_DIR")
_PINS = ("policy", "tables", "readiness", "plan", "backup", "restore", "boundary")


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


def run_stages(run_role, stage_file, *, load_pins, image: str) -> dict:
    """Keep admission closed until all four observation stages finish."""
    run_role("suspend")
    verified = load_pins()
    pins = verified["pins"]
    policy_pin = pins["policy"]
    shared = ("--inputs", "/run/measurement", "--keys", "/run/keys",
              "--policy-pin", policy_pin, "--policy-key-id", verified["policy_key_id"])
    classes = run_role("classes", *shared, "--tables-pin", pins["tables"])
    classes_pin = stage_file("classes", classes)
    application = run_role("readiness", *shared, "--classes-pin", classes_pin, "--readiness-plan-pin", pins["readiness"])
    application_pin = stage_file("application", application)
    support = run_role("support", "--inputs", "/run/issuer-inputs", "--keys", "/run/keys", "--archive", "/run/archive",
                       "--output", "/run/evidence", "--policy-pin", policy_pin, "--plan-pin", pins["plan"],
                       "--application-pin", application_pin, "--backup-pin", pins["backup"], "--restore-pin", pins["restore"],
                       "--boundary-pin", pins["boundary"])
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
        base = ["docker", "compose", "--project-name", project, "--file", str(compose)]
        if multicluster:
            base.extend(("--file", str(compose.with_name("compose.storage-observer.multicluster.yaml"))))
        base.extend(("--profile", "storage-observation"))
        invocation = uuid.uuid4().hex[:12]

        def run_role(role, *args):
            if role not in _ROLES:
                raise ValueError("STORAGE_CYCLE_ROLE_INVALID")
            service = f"storage-observation-{role}"
            name = f"{project}-d11-{invocation}-{role}"
            try:
                completed = subprocess.run([*base, "run", "--name", name, "--rm", "--no-deps", "-T", service, *args],
                                           capture_output=True, timeout=300)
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
                raise ValueError("STORAGE_CYCLE_" + role.upper() + "_FAILED")
            return completed.stdout

        def stage_file(kind, payload):
            value = json.loads(payload)
            if not isinstance(value, dict):
                raise ValueError("STORAGE_CYCLE_STAGE_OUTPUT_INVALID")
            path = (dirs["MEASUREMENT_INPUTS"] / "class-metrics.json" if kind == "classes"
                    else dirs["ISSUER_INPUTS"] / "application.json")
            return _atomic_stage(path, payload)

        def load_pins():
            output = run_role("pins", "--inputs", "/run/pins", "--trust", "/run/pins-trust", "--key-id", key_id,
                              "--policy", "/run/policy", "--project", project, "--instance", instance,
                              "--profile", profile, "--image", image)
            return _adopt_verified_pins(output, dirs["ADMISSION_DIR"] / "cycle-pins-state.json")

        flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        with os.fdopen(os.open(dirs["ADMISSION_DIR"] / ".observation-cycle.lock", flags, 0o600), "rb+") as lock:
            if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
                raise ValueError("STORAGE_CYCLE_LOCK_INVALID")
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("STORAGE_CYCLE_BUSY") from None
            result = run_stages(run_role, stage_file, load_pins=load_pins, image=image)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        message = str(exc)
        print(message if re.fullmatch(r"STORAGE_[A-Z0-9_]+", message) else "STORAGE_CYCLE_FAILED", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
