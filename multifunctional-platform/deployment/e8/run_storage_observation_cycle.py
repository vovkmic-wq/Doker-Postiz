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
_ROLES = ("suspend", "classes", "readiness", "support", "publish")
_DIRS = ("ADMISSION_DIR", "MEASUREMENT_INPUTS", "MEASUREMENT_KEYS", "ISSUER_INPUTS", "ISSUER_KEYS",
         "ISSUER_ARCHIVE", "EVIDENCE_DIR", "PUBLISHER_KEYS", "DATA_VIEW")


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


def run_stages(run_role, stage_file, *, policy_pin: str, policy_key_id: str, tables_pin: str,
               readiness_pin: str, plan_pin: str, backup_pin: str, restore_pin: str, image: str) -> dict:
    """Keep admission closed until all four observation stages finish."""
    run_role("suspend")
    shared = ("--inputs", "/run/measurement", "--keys", "/run/keys",
              "--policy-pin", policy_pin, "--policy-key-id", policy_key_id)
    classes = run_role("classes", *shared, "--tables-pin", tables_pin)
    classes_pin = stage_file("classes", classes)
    application = run_role("readiness", *shared, "--classes-pin", classes_pin, "--readiness-plan-pin", readiness_pin)
    application_pin = stage_file("application", application)
    support = run_role("support", "--inputs", "/run/issuer-inputs", "--keys", "/run/keys", "--archive", "/run/archive",
                       "--output", "/run/evidence", "--policy-pin", policy_pin, "--plan-pin", plan_pin,
                       "--application-pin", application_pin, "--backup-pin", backup_pin, "--restore-pin", restore_pin)
    if not _SHA.fullmatch(support.decode("ascii").strip()):
        raise ValueError("STORAGE_CYCLE_SUPPORT_OUTPUT_INVALID")
    response = json.loads(run_role(
        "publish", "--inputs", "/run/admission", "--evidence", "/run/evidence", "--keys", "/run/keys",
        "--policy-pin", policy_pin, "--image-digest", image,
    ))
    if (not isinstance(response, dict) or set(response) != {"snapshot_id", "published"}
            or response["published"] is not True or not isinstance(response["snapshot_id"], str)
            or not re.fullmatch(r"obs-[0-9a-f]{64}", response["snapshot_id"])):
        raise ValueError("STORAGE_CYCLE_PUBLISH_OUTPUT_INVALID")
    return response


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
        policy_key_id = env["STORAGE_POLICY_KEY_ID"]
        pins = {field.lower() + "_pin": env["STORAGE_" + field + "_SHA256"]
                for field in ("POLICY", "TABLES", "READINESS", "PLAN", "BACKUP", "RESTORE")}
        if (not _NAME.fullmatch(project) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image)
                or not _ID.fullmatch(policy_key_id) or any(not _SHA.fullmatch(value) for value in pins.values())):
            raise ValueError("STORAGE_CYCLE_PIN_INVALID")
        networks = [env["STORAGE_POSTGRES_NETWORK"], env["STORAGE_HEALTH_NETWORK"]]
        if len(set(networks)) != 2 or any(not _NAME.fullmatch(name) for name in networks):
            raise ValueError("STORAGE_CYCLE_NETWORK_SCOPE_INVALID")
        for network in networks:
            result = subprocess.run(["docker", "network", "inspect", network], capture_output=True, check=True, timeout=10)
            rows = json.loads(result.stdout)
            if len(rows) != 1 or rows[0]["Name"] != network or rows[0]["Internal"] is not True or rows[0]["Driver"] != "bridge":
                raise ValueError("STORAGE_CYCLE_NETWORK_SCOPE_INVALID")
        compose = Path(__file__).resolve().parents[2] / "profiles" / "compose.storage-observer.yaml"
        base = ["docker", "compose", "--project-name", project, "--file", str(compose), "--profile", "storage-observation"]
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

        flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        with os.fdopen(os.open(dirs["ADMISSION_DIR"] / ".observation-cycle.lock", flags, 0o600), "rb+") as lock:
            if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
                raise ValueError("STORAGE_CYCLE_LOCK_INVALID")
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("STORAGE_CYCLE_BUSY") from None
            result = run_stages(run_role, stage_file, **pins, policy_key_id=policy_key_id, image=image)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        message = str(exc)
        print(message if re.fullmatch(r"STORAGE_[A-Z0-9_]+", message) else "STORAGE_CYCLE_FAILED", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
