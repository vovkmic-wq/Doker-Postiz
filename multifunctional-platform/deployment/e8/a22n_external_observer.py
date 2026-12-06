"""Read-only external capacity probe for the isolated NEWS RU runs.

This module never configures the host or guest. It uses pinned OpenSSH inputs
and a fixed QGA command to read capacity counters from the approved mount.
"""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import socket
import stat
import subprocess
import sys
import time
from contextlib import contextmanager
from typing import Any

from a22n_execution_gate import ExecutionGateError, require_news_russian_executable_plan
from capacity_observer import interval
from guest_capacity import STABLE_GUEST_ERROR_CODES, validate_a22n_container_storage, validate_pressure
from omv_d12_capacity_observer import _parse_sample
from strict_json import loads as strict_json_loads


PVE_HOST = "10.20.30.69"
VMID = "102"
MOUNT = "/srv/max-postiz-e1"
MOUNT_UUID = "7d98e85c-89b0-427d-a602-e6918991106c"
GUEST_SCRIPT = "/srv/max-postiz-e1/a22n/guest_capacity.py"
PINNED_GUEST_CAPACITY_SHA256 = "cce02aca33fce119cef4f64aae3293451e2604a732785f88a3c0582245f888be"
GUEST_HELPER_FAILURE_CODES = {
    "guest_mount_uuid_mismatch", "guest_helper_path_untrusted", "guest_helper_changed",
    "guest_helper_hash_mismatch", "guest_helper_output_invalid", "guest_helper_failed",
} | STABLE_GUEST_ERROR_CODES
MAX_TIMEOUT = 90
VM113_PROBE_COMMAND = "a22n-vm113-capacity"
# Populate only from an independently verified deployment receipt. Empty pins
# deliberately fail closed; caller-supplied files alone are not trust anchors.
PINNED_PVE_HOSTKEY_SHA256 = "SHA256:tXtSfkZpliFdKKHbV7hE4Yc5X7jAoIQXNq84kuZx9Ac"
PINNED_IDENTITY_FILE_SHA256 = ""
VM113_PVE_HOST = "10.20.30.142"
VM113_HOSTKEY_SHA256 = "SHA256:/C3446rWb3RnNFmBhwn5YJyQqvh0sRQ0QnnzRHQWt7c"
VM113_IDENTITY_FILE_SHA256 = "acb7ad4d24b1a15a5d3dd709f02b0c8160ccde8547a2c2ece309509e3462c4cb"


def _failure(code: str, durations: dict[str, int | None], **extra: Any) -> dict:
    return {
        "state": "probe_unavailable",
        "probe_failure_code": code,
        "probe_stage_durations_ms": durations,
        **extra,
    }


def _duration(started: int) -> int:
    return max(0, round((time.perf_counter_ns() - started) / 1_000_000))


def _guest_loader_code(*, guest_script: str = GUEST_SCRIPT, mount: str = MOUNT,
                       mount_uuid: str = MOUNT_UUID,
                       helper_sha256: str = PINNED_GUEST_CAPACITY_SHA256,
                       root: str = "/") -> str:
    """Return the fixed guest-side verifier/runner for the pinned helper bytes."""
    return f'''import contextlib, hashlib, io, json, os, stat, subprocess, sys
mount = {mount!r}
mount_uuid = {mount_uuid!r}
helper = {guest_script!r}
expected_sha256 = {helper_sha256!r}
root = {root!r}
def fail(code):
    sys.stdout.write(json.dumps({{"error_code": code}}, separators=(",", ":")))
    raise SystemExit(0)
def same(a, b):
    return (a.st_dev, a.st_ino, a.st_mode, a.st_size, a.st_mtime_ns, a.st_ctime_ns) == (b.st_dev, b.st_ino, b.st_mode, b.st_size, b.st_mtime_ns, b.st_ctime_ns)
fds = []
try:
    mounted = subprocess.run(["findmnt", "-n", "-o", "UUID", "--target", mount], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=5, check=False)
    if mounted.returncode != 0 or mounted.stdout.strip() != mount_uuid:
        fail("guest_mount_uuid_mismatch")
    parts = helper.lstrip("/").split("/")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    current = os.open(root, flags)
    fds.append(current)
    for component in parts[:-1]:
        next_fd = os.open(component, flags, dir_fd=current)
        fds.append(next_fd)
        current = next_fd
        if component in ("srv", "max-postiz-e1", "a22n"):
            parent = os.fstat(current)
            if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0 or parent.st_gid != 0
                    or parent.st_mode & 0o022):
                fail("guest_helper_path_untrusted")
    file_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=current)
    fds.append(file_fd)
    before = os.fstat(file_fd)
    if (not stat.S_ISREG(before.st_mode) or before.st_uid != 0 or before.st_gid != 0
            or before.st_mode & 0o022):
        fail("guest_helper_path_untrusted")
    data = bytearray()
    while True:
        chunk = os.read(file_fd, 1048576)
        if not chunk:
            break
        data.extend(chunk)
    after_read = os.fstat(file_fd)
    named = os.stat(parts[-1], dir_fd=current, follow_symlinks=False)
    if not same(before, after_read) or not same(after_read, named):
        fail("guest_helper_changed")
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        fail("guest_helper_hash_mismatch")
    captured = io.StringIO()
    sys.argv = [helper, "--a22n", mount]
    with contextlib.redirect_stdout(captured):
        exec(compile(bytes(data), helper, "exec"), {{"__name__": "__main__", "__file__": helper}})
    after_exec = os.fstat(file_fd)
    named_after_exec = os.stat(parts[-1], dir_fd=current, follow_symlinks=False)
    if not same(after_read, after_exec) or not same(after_exec, named_after_exec):
        fail("guest_helper_changed")
    mounted_after = subprocess.run(["findmnt", "-n", "-o", "UUID", "--target", mount], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=5, check=False)
    if mounted_after.returncode != 0 or mounted_after.stdout.strip() != mount_uuid:
        fail("guest_mount_uuid_mismatch")
    sample = json.loads(captured.getvalue())
    if not isinstance(sample, dict):
        fail("guest_helper_output_invalid")
    sys.stdout.write(json.dumps(sample, separators=(",", ":"), allow_nan=False))
except SystemExit:
    raise
except Exception:
    fail("guest_helper_failed")
finally:
    for fd in reversed(fds):
        try:
            os.close(fd)
        except OSError:
            pass
'''


def _remote_wrapper(timeout: int, *, target_vm113: bool = False) -> str:
    """Build a fixed read-only command for the selected guest."""
    if target_vm113:
        from omv_vm113_capacity_probe import _guest_argv

        guest_argv = _guest_argv()
    else:
        guest_argv = ["python3", "-c", _guest_loader_code()]
    vmid = "113" if target_vm113 else VMID
    return f'''import json, subprocess, time
command = ["qm", "guest", "exec", "{vmid}", "--timeout", "{timeout}", "--", *{guest_argv!r}]
started = time.perf_counter_ns()
try:
 result = subprocess.run(command, capture_output=True, timeout={timeout + 5}, check=False)
 response = {{"status":"returned","returncode":result.returncode,"stdout":result.stdout.decode("utf-8","replace"),"stderr_nonempty":bool(result.stderr)}}
except subprocess.TimeoutExpired:
 response = {{"status":"timeout"}}
except OSError:
 response = {{"status":"spawn_error"}}
response["qga_elapsed_ms"] = max(0, round((time.perf_counter_ns()-started)/1_000_000))
print(json.dumps(response,separators=(",",":")))
'''


def _ssh_command(identity: Path, known_hosts: Path, remote: str, host: str = PVE_HOST) -> list[str]:
    return [
        "ssh",
        "-T",
        "-i",
        str(identity),
        "-o",
        "BatchMode=yes",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "PreferredAuthentications=publickey",
        "-o",
        "PasswordAuthentication=no",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "HostKeyAlgorithms=ssh-ed25519",
        "-o",
        "UserKnownHostsFile=" + str(known_hosts),
        "-o",
        "GlobalKnownHostsFile=/dev/null",
        "-o",
        "UpdateHostKeys=no",
        "-o",
        "ConnectTimeout=8",
        "-o",
        "ConnectionAttempts=1",
        "root@" + host,
        remote,
    ]


def _classify_ssh(stderr: bytes) -> str:
    value = stderr.decode("utf-8", "ignore").lower()
    if "host key verification failed" in value or "remote host identification has changed" in value:
        return "ssh_host_key_mismatch"
    if "permission denied" in value:
        return "ssh_auth_denied"
    if "timed out" in value:
        return "ssh_timeout"
    if "no route to host" in value or "network is unreachable" in value:
        return "ssh_route_unavailable"
    return "ssh_command_failed"


def _guest_helper_error(raw: str) -> str | None:
    """Accept only fixed, non-sensitive guest preflight error codes."""
    try:
        value = strict_json_loads(raw)
    except (ValueError, UnicodeDecodeError):
        return None
    code = value.get("error_code") if isinstance(value, dict) and set(value) == {"error_code"} else None
    return code if isinstance(code, str) and code in GUEST_HELPER_FAILURE_CODES else None


def _safe_file(path: Path, *, private: bool) -> bool:
    """Reject symlinked path components and files writable by other users."""
    absolute = path.absolute()
    cursor = Path(absolute.anchor)
    try:
        for component in absolute.parts[1:-1]:
            cursor = cursor / component
            if cursor.is_symlink():
                return False
        if path.is_symlink() or not path.is_file():
            return False
        info = path.stat()
        if hasattr(os, "getuid") and info.st_uid != os.getuid():
            return False
        mode = info.st_mode & 0o777
        return os.name == "nt" or ((mode & 0o077 == 0) if private else (mode & 0o022 == 0))
    except OSError:
        return False


def _validate_private_directory(path: Path) -> bool:
    absolute = path.absolute()
    cursor = Path(absolute.anchor)
    try:
        for component in absolute.parts[1:]:
            cursor = cursor / component
            if cursor.is_symlink():
                return False
        if not path.is_dir():
            return False
        info = path.stat()
        if hasattr(os, "getuid") and info.st_uid != os.getuid():
            return False
        return os.name == "nt" or info.st_mode & 0o077 == 0
    except OSError:
        return False


def _known_host_fingerprint(path: Path, host: str = PVE_HOST) -> str | None:
    """Extract the pinned host public-key fingerprint without printing its key."""
    try:
        rows = path.read_text(encoding="ascii").splitlines()
        keys = [line.split() for line in rows if line.strip() and not line.lstrip().startswith("#")]
        matching = [parts for parts in keys if len(parts) >= 3 and host in parts[0].split(",")]
        if len(matching) != 1 or matching[0][1] != "ssh-ed25519":
            return None
        raw = base64.b64decode(matching[0][2], validate=True)
        return "SHA256:" + base64.b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
    except (OSError, UnicodeError, ValueError):
        return None


def _target_pins(target_vm113: bool) -> tuple[str, str, str]:
    if target_vm113:
        return VM113_PVE_HOST, VM113_HOSTKEY_SHA256, VM113_IDENTITY_FILE_SHA256
    return PVE_HOST, PINNED_PVE_HOSTKEY_SHA256, PINNED_IDENTITY_FILE_SHA256


def _trust_inputs(identity: Path, known_hosts: Path, target_vm113: bool = False) -> bool:
    host, hostkey_pin, identity_pin = _target_pins(target_vm113)
    if not hostkey_pin or not identity_pin:
        return False
    if not _safe_file(identity, private=True) or not _safe_file(known_hosts, private=True):
        return False
    try:
        identity_sha = hashlib.sha256(identity.read_bytes()).hexdigest()
    except OSError:
        return False
    return (
        identity_sha == identity_pin
        and _known_host_fingerprint(known_hosts, host) == hostkey_pin
    )


def require_trust_preflight(identity: Path, known_hosts: Path, target_vm113: bool = False) -> None:
    """Fatal before journal/lock creation unless compiled pins and files match."""
    _, hostkey_pin, identity_pin = _target_pins(target_vm113)
    if not isinstance(identity_pin, str) or not re.fullmatch(
        r"[0-9a-f]{64}", identity_pin
    ):
        raise ValueError("A22N_IDENTITY_PIN_INVALID")
    if not isinstance(hostkey_pin, str) or not re.fullmatch(
        r"SHA256:[A-Za-z0-9+/]{43}", hostkey_pin
    ):
        raise ValueError("A22N_PVE_HOSTKEY_PIN_INVALID")
    if not _trust_inputs(identity, known_hosts, target_vm113):
        raise ValueError("A22N_OBSERVER_TRUST_PREFLIGHT_FAILED")


def probe_once(
    identity: Path,
    known_hosts: Path,
    *,
    host: str = PVE_HOST,
    vmid: str = VMID,
    timeout: int = 60,
    slot_deadline: float | None = None,
    target_vm113: bool = False,
) -> dict:
    """Perform one bounded read-only probe; host and guest are allowlisted."""
    durations: dict[str, int | None] = {
        "route": None,
        "pve_tcp_connect": None,
        "ssh_qga_roundtrip": None,
        "qga_exec": None,
        "guest_format": None,
    }
    expected_host, _, _ = _target_pins(target_vm113)
    if host != expected_host or str(vmid) != ("113" if target_vm113 else VMID):
        return _failure("target_not_allowlisted", durations)
    if not 1 <= timeout <= MAX_TIMEOUT:
        return _failure("timeout_invalid", durations)
    if not _trust_inputs(identity, known_hosts, target_vm113):
        return _failure("ssh_trust_unpinned_or_invalid", durations)

    def stage_timeout(default: float) -> float | None:
        if slot_deadline is None:
            return default
        remaining = slot_deadline - time.monotonic() - 0.5
        return min(default, remaining) if remaining > 0 else None

    started = time.perf_counter_ns()
    route_timeout = stage_timeout(3)
    if route_timeout is None:
        return _failure("slot_budget_exhausted", durations)
    try:
        route = subprocess.run(
            ["ip", "route", "get", host],
            capture_output=True,
            timeout=route_timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        durations["route"] = _duration(started)
        return _failure("route_unavailable", durations)
    durations["route"] = _duration(started)
    if route.returncode:
        return _failure("route_unavailable", durations)
    match = re.search(rb"\bdev\s+([A-Za-z0-9_.-]+)", route.stdout)
    if not match:
        return _failure("route_output_invalid", durations)
    started = time.perf_counter_ns()
    tcp_timeout = stage_timeout(5)
    if tcp_timeout is None:
        durations["pve_tcp_connect"] = _duration(started)
        return _failure("slot_budget_exhausted", durations)
    try:
        with socket.create_connection((host, 22), timeout=min(4, tcp_timeout)):
            pass
    except OSError:
        durations["pve_tcp_connect"] = _duration(started)
        return _failure("pve_tcp_unavailable", durations)
    durations["pve_tcp_connect"] = _duration(started)
    try:
        remote = (
            f"{VM113_PROBE_COMMAND} {timeout}" if target_vm113
            else "python3 -c " + shlex.quote(_remote_wrapper(timeout))
        )
    except (OSError, ValueError):
        return _failure("guest_helper_hash_mismatch", durations)
    started = time.perf_counter_ns()
    ssh_timeout = stage_timeout(timeout + 18)
    if ssh_timeout is None:
        durations["ssh_qga_roundtrip"] = _duration(started)
        return _failure("slot_budget_exhausted", durations)
    try:
        result = subprocess.run(
            _ssh_command(identity, known_hosts, remote, host),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=ssh_timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        durations["ssh_qga_roundtrip"] = _duration(started)
        return _failure("ssh_timeout", durations)
    except OSError:
        durations["ssh_qga_roundtrip"] = _duration(started)
        return _failure("ssh_spawn_error", durations)
    durations["ssh_qga_roundtrip"] = _duration(started)
    if result.returncode:
        return _failure(_classify_ssh(result.stderr), durations)
    try:
        bridge = strict_json_loads(result.stdout)
    except ValueError as exc:
        if str(exc) == "JSON_DUPLICATE_KEY":
            return _failure("qga_duplicate_json_key", durations)
        return _failure("qga_invalid_json", durations)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _failure("qga_invalid_json", durations)
    if not isinstance(bridge, dict) or bridge.get("status") not in {
        "returned",
        "timeout",
        "spawn_error",
    }:
        return _failure("qga_schema_invalid", durations)
    if type(bridge.get("qga_elapsed_ms")) is int and bridge["qga_elapsed_ms"] >= 0:
        durations["qga_exec"] = bridge["qga_elapsed_ms"]
    if bridge["status"] == "timeout":
        return _failure("qga_timeout", durations)
    if bridge["status"] == "spawn_error":
        return _failure("qga_spawn_error", durations)
    if bridge.get("returncode") != 0 or bridge.get("stderr_nonempty") is True:
        return _failure("qga_command_failed", durations)
    raw = bridge.get("stdout")
    if not isinstance(raw, str):
        return _failure("guest_output_missing", durations)
    guest_error = _guest_helper_error(raw)
    if guest_error is not None:
        return _failure(guest_error, durations)
    started = time.perf_counter_ns()
    if target_vm113:
        from omv_vm113_capacity_probe import _parse_vm113_sample

        sample, error = _parse_vm113_sample(raw)
    else:
        sample, error = _parse_sample(raw)
    durations["guest_format"] = _duration(started)
    if error or sample is None:
        return _failure("guest_output_invalid", durations)
    if not target_vm113:
        error = _legacy_storage_evidence(sample, raw)
        if error is not None:
            return _failure(error, durations)
    return {
        "state": "observed",
        "sample": sample,
        "probe_failure_code": None,
        "probe_stage_durations_ms": durations,
        "route_device": match.group(1).decode("ascii"),
    }


def _legacy_storage_evidence(sample: dict, raw: str) -> str | None:
    try:
        raw_row = strict_json_loads(raw)
        if "pressure" not in raw_row:
            return "guest_pressure_missing"
        sample["pressure"] = validate_pressure(raw_row["pressure"])
        if "docker_storage" not in raw_row:
            return "guest_docker_storage_missing"
        try:
            sample["docker_storage"] = validate_a22n_container_storage(raw_row["docker_storage"])
        except ValueError:
            return "guest_docker_storage_invalid"
    except ValueError as exc:
        if str(exc) == "JSON_DUPLICATE_KEY":
            return "guest_duplicate_json_key"
        return "guest_pressure_invalid"
    except (TypeError, KeyError):
        return "guest_pressure_invalid"
    return None


def probe_with_retry(
    identity: Path, known_hosts: Path, *, timeout: int = 60, slot_deadline: float | None = None,
    target_vm113: bool = False,
) -> dict:
    """Retry one read-only probe only while the same slot still has time."""
    target = {"host": VM113_PVE_HOST, "vmid": "113", "target_vm113": True} if target_vm113 else {}
    first = probe_once(identity, known_hosts, timeout=timeout, slot_deadline=slot_deadline, **target)
    if first["state"] == "observed":
        first["probe_attempts"] = 1
        return first
    code = first.get("probe_failure_code")
    if code not in {
        "route_unavailable",
        "pve_tcp_unavailable",
        "ssh_timeout",
        "ssh_route_unavailable",
        "ssh_command_failed",
        "ssh_spawn_error",
    }:
        first["probe_attempts"] = 1
        return first
    if slot_deadline is not None and time.monotonic() + 1 >= slot_deadline:
        first["probe_attempts"] = 1
        first["retry_skipped_code"] = "slot_budget_exhausted"
        return first
    second = probe_once(identity, known_hosts, timeout=timeout, slot_deadline=slot_deadline, **target)
    second["probe_attempts"] = 2
    second["retry_failure_code"] = code
    return second


@contextmanager
def _exclusive_lock(path: Path, *, timeout: float = 2.0):
    if not _validate_private_directory(path.parent) or path.is_symlink():
        raise ValueError("A22N_LOCK_PATH_INVALID")
    if not 0 <= timeout <= 10:
        raise ValueError("A22N_LOCK_TIMEOUT_INVALID")
    flags = os.O_RDWR | os.O_CREAT
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("A22N_LOCK_FILE_INVALID")
        if hasattr(os, "getuid") and info.st_uid != os.getuid():
            raise ValueError("A22N_LOCK_FILE_INVALID")
        if os.name != "nt" and info.st_mode & 0o077:
            raise ValueError("A22N_LOCK_FILE_INVALID")
        lock_deadline = time.monotonic() + timeout
        while True:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                remaining = lock_deadline - time.monotonic()
                if remaining <= 0:
                    raise ValueError("A22N_LOCK_TIMEOUT") from None
                time.sleep(min(0.05, remaining))
        yield
    finally:
        if os.name == "nt":
            import msvcrt

            try:
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def append_observation(path: Path, row: dict, sequence: int) -> dict:
    with _exclusive_lock(path.with_suffix(path.suffix + ".lock")):
        return _append_observation_locked(path, row, sequence)


def _append_observation_locked(path: Path, row: dict, sequence: int) -> dict:
    """Append one capacity_observer-compatible JSONL record durably."""
    if sequence < 0 or path.is_symlink() or not path.parent.is_dir():
        raise ValueError("A22N_OUTPUT_INVALID")
    previous = None
    if not _validate_private_directory(path.parent):
        raise ValueError("A22N_OUTPUT_DIRECTORY_INVALID")
    if path.exists() and (path.is_symlink() or not path.is_file()):
        raise ValueError("A22N_OUTPUT_INVALID")
    if path.exists():
        if sequence == 0:
            raise ValueError("A22N_JOURNAL_ALREADY_EXISTS")
        with path.open("r", encoding="utf-8") as source:
            for line in source:
                previous = json.loads(line)
        if previous is not None and previous.get("sequence") != sequence - 1:
            raise ValueError("A22N_SEQUENCE_MISMATCH")
    elif sequence != 0:
        raise ValueError("A22N_SEQUENCE_MISMATCH")
    row = dict(row)
    row.update(sequence=sequence, observed_at=datetime.now(timezone.utc).isoformat())
    if previous is not None:
        row.update(
            interval(
                previous,
                row,
                120,
                observer_elapsed=(
                    datetime.now(timezone.utc) - datetime.fromisoformat(previous["observed_at"])
                ).total_seconds(),
            )
        )
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if sequence == 0:
        flags |= os.O_EXCL
    fd = os.open(path, flags, 0o600)
    try:
        with os.fdopen(fd, "a", encoding="utf-8", newline="\n", closefd=False) as stream:
            stream.write(json.dumps(row, allow_nan=False, separators=(",", ":")) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        os.close(fd)
    return row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--identity", type=Path, required=True)
    parser.add_argument("--known-hosts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--period", type=int, default=120)
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--plan-status")
    parser.add_argument("--target-vm113", action="store_true")
    args = parser.parse_args(argv)
    if args.count < 1 or args.period <= args.timeout or args.timeout > MAX_TIMEOUT:
        parser.error("invalid bounded observation schedule")
    try:
        require_news_russian_executable_plan({"plan_status": args.plan_status})
    except ExecutionGateError as exc:
        parser.error(str(exc))
    try:
        require_trust_preflight(args.identity, args.known_hosts, args.target_vm113)
    except ValueError as exc:
        parser.error(str(exc))
    if args.output.exists() or args.output.is_symlink():
        parser.error("each A22-N window requires a new journal path")
    try:
        deadline = time.monotonic()
        with _exclusive_lock(args.output.parent / ".a22n-observer.lock"):
            for index in range(args.count):
                time.sleep(max(0, deadline - time.monotonic()))
                slot_deadline = deadline + args.period - 2
                row = probe_with_retry(
                    args.identity,
                    args.known_hosts,
                    timeout=args.timeout,
                    slot_deadline=slot_deadline,
                    target_vm113=args.target_vm113,
                )
                saved = append_observation(args.output, row, index)
                print(
                    json.dumps(
                        {
                            key: saved[key]
                            for key in ("sequence", "observed_at", "state", "probe_failure_code")
                        },
                        separators=(",", ":"),
                    ),
                    flush=True,
                )
                deadline += args.period
                if time.monotonic() >= deadline:
                    raise ValueError("A22N_SLOT_OVERRUN")
        return 0
    except (OSError, ValueError, TypeError) as exc:
        code = str(exc) if str(exc).startswith("A22N_") else "A22N_OBSERVER_FAILED"
        print(json.dumps({"schema": "a22n-observer-error-v1", "error": code}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
