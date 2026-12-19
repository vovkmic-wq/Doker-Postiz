"""Pure static validator for canonical merged NEWS RU Compose artifacts.

No CLI/Compose/Docker invocation is performed here. Bind-source receipts are
computed from local bytes: files hash their content; directories hash canonical
JSON entries sorted by relative POSIX path, with entry type/mode and each file
content SHA. Symlinks and special files are rejected. The result is always
candidate-only. Source and receipt hashes are provenance, not signatures or
evidence that image defaults/secrets were independently inspected.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import stat
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from a22n_execution_gate import ExecutionGateError, require_news_russian_executable_plan
from strict_json import loads as strict_json_loads


SCHEMA_PATH = Path(__file__).with_name("a22n-canonical-stack-lock.schema.json")
MANIFEST_PATH = Path(__file__).with_name("a22n-canonical-input-manifest.json")
SAFE_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}\Z")
INSTANCE_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,95}\Z")
PINNED_REF = re.compile(r".+@sha256:[a-f0-9]{64}\Z")
PINNED_IMAGE_ID = re.compile(r"sha256:[a-f0-9]{64}\Z")
NONROOT_UID_GID = re.compile(r"[1-9][0-9]*:[1-9][0-9]*\Z")
SECRET_KEY = re.compile(r"(?i)(?:password|passwd|secret|token|credential|cookie|authorization|api[_-]?key|private[_-]?key|(?:^|_)dsn(?:_|$))")
INLINE_SECRET = re.compile(r"(?i)(?:\b(?:bearer|basic)\s+\S{8,}|\b[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@|-----BEGIN .*PRIVATE KEY-----)")
SUPPORTED_SERVICE_KEYS = {
    "image", "build", "environment", "secrets", "depends_on", "init", "pull_policy", "restart",
    "stop_grace_period", "healthcheck", "read_only", "user", "privileged", "cap_drop", "cap_add",
    "devices", "security_opt", "pid", "ipc", "uts", "cgroup", "network_mode", "networks", "volumes",
    "tmpfs", "ports", "expose", "deploy", "cpus", "mem_limit", "memswap_limit", "pids_limit", "shm_size",
    "labels", "logging", "entrypoint", "command", "working_dir", "hostname", "domainname", "sysctls",
    "group_add", "runtime", "ulimits", "oom_kill_disable", "oom_score_adj", "platform", "extends",
}
FORBIDDEN_PATHS = ("/", "/proc", "/sys", "/dev", "/var/run/docker.sock", "/run/docker.sock")


class CanonicalPrestartError(ValueError):
    """Stable failure for an incomplete or unsafe canonical stack artifact."""


def _fail(code: str) -> None:
    raise CanonicalPrestartError(code)


def _is_nonroot_uid_gid(value: Any) -> bool:
    return isinstance(value, str) and NONROOT_UID_GID.fullmatch(value) is not None


def _sha(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _validate_lock(lock: dict[str, Any]) -> None:
    try:
        schema = strict_json_loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        errors = list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(lock))
    except (OSError, ValueError, UnicodeError) as exc:
        raise CanonicalPrestartError("A22N_CANONICAL_LOCK_SCHEMA_INVALID") from exc
    if errors:
        _fail("A22N_CANONICAL_LOCK_SCHEMA_INVALID")


def _manifest_hash(manifest: dict[str, Any]) -> str:
    return _sha(manifest)


def _canonical_abs(value: Any, code: str) -> str:
    if not isinstance(value, str) or not value.startswith("/") or "\\" in value or "\x00" in value:
        _fail(code)
    if any(part in {".", ".."} for part in value.split("/")):
        _fail(code)
    parts = [part for part in value.split("/") if part]
    normalized = "/" + "/".join(parts)
    if normalized == "/" or normalized != value:
        _fail(code)
    if any(normalized == item or (item != "/" and normalized.startswith(item.rstrip("/") + "/"))
           for item in FORBIDDEN_PATHS):
        _fail(code)
    return normalized


def _supports_dirfd_nofollow() -> bool:
    return (
        os.name == "posix"
        and os.open in getattr(os, "supports_dir_fd", set())
        and os.stat in getattr(os, "supports_dir_fd", set())
        and os.listdir in getattr(os, "supports_fd", set())
        and hasattr(os, "O_DIRECTORY")
        and hasattr(os, "O_NOFOLLOW")
    )


def _host_path_test(value: str, filesystem_root: Path, code: str) -> tuple[Path, Path]:
    """Path-based fallback used only by an explicit isolated unit-test seam."""
    canonical = _canonical_abs(value, code)
    if filesystem_root.is_symlink():
        _fail(code)
    try:
        root = filesystem_root.resolve(strict=True)
        if not root.is_dir():
            _fail(code)
        mapped = root.joinpath(*canonical.lstrip("/").split("/"))
        current = root
        for component in canonical.lstrip("/").split("/"):
            current = current / component
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode):
                _fail(code)
        resolved = mapped.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, RuntimeError, ValueError):
        _fail(code)
    return mapped, resolved


def _open_host_path(value: str, filesystem_root: Path, code: str, *,
                    test_filesystem: bool = False) -> tuple[int, os.stat_result, Path]:
    """Open every host path component with openat/O_NOFOLLOW or fail closed.

    Non-POSIX path traversal is allowed only for an explicitly supplied isolated
    test filesystem. Production callers never fall back to string/path checks.
    """
    canonical = _canonical_abs(value, code)
    parts = canonical.lstrip("/").split("/")
    mapped = filesystem_root.joinpath(*parts)
    if _supports_dirfd_nofollow():
        current_fd = None
        try:
            current_fd = os.open(filesystem_root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            for index, component in enumerate(parts):
                flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
                if index < len(parts) - 1:
                    flags |= os.O_DIRECTORY
                next_fd = os.open(component, flags, dir_fd=current_fd)
                os.close(current_fd)
                current_fd = next_fd
            info = os.fstat(current_fd)
            return current_fd, info, mapped
        except (OSError, TypeError, NotImplementedError):
            if current_fd is not None:
                os.close(current_fd)
            _fail(code)
    if not test_filesystem or filesystem_root == Path("/"):
        _fail("A22N_CANONICAL_SECURE_OPEN_UNAVAILABLE")
    mapped, _resolved = _host_path_test(canonical, filesystem_root, code)
    try:
        fd = os.open(mapped, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
        return fd, os.fstat(fd), mapped
    except OSError:
        _fail(code)


def _host_path(value: str, filesystem_root: Path, code: str, *,
               test_filesystem: bool = False) -> tuple[Path, Path]:
    """Validate all path components by descriptor walk, returning mapped paths."""
    fd, _info, mapped = _open_host_path(value, filesystem_root, code,
                                        test_filesystem=test_filesystem)
    os.close(fd)
    # A successful no-follow walk makes the canonical path its own resolution.
    return mapped, mapped


def _file_metadata(info: os.stat_result, path: Path | None = None) -> tuple[int, int, int]:
    """Return owner, group, and permission bits for fail-closed host checks."""
    if not hasattr(info, "st_uid") or not hasattr(info, "st_gid"):
        _fail("A22N_CANONICAL_SECRET_METADATA_UNAVAILABLE")
    return info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)


def _hash_regular_fd(fd: int, code: str) -> tuple[str, os.stat_result]:
    """Hash an already securely opened regular file and reject concurrent mutation."""
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            _fail(code)
        os.lseek(fd, 0, os.SEEK_SET)
        digest = hashlib.sha256()
        while chunk := os.read(fd, 1024 * 1024):
            digest.update(chunk)
        after = os.fstat(fd)
        if (before.st_dev, before.st_ino, before.st_mode, before.st_size,
                before.st_mtime_ns, before.st_ctime_ns) != (
                after.st_dev, after.st_ino, after.st_mode, after.st_size,
                after.st_mtime_ns, after.st_ctime_ns):
            _fail(code)
        return digest.hexdigest(), after
    except OSError:
        _fail(code)


def _identity(info: os.stat_result) -> tuple[int, int, int, int, int, int]:
    """Return metadata used to bind a descriptor to its current pathname."""
    return (
        info.st_dev, info.st_ino, info.st_mode, info.st_size,
        info.st_mtime_ns, info.st_ctime_ns,
    )


def _verify_path_still_names(value: str, filesystem_root: Path, expected: os.stat_result,
                             code: str, *, test_filesystem: bool = False) -> None:
    """Repeat the full no-follow walk after hashing and require the same inode."""
    fd, _opened, _mapped = _open_host_path(
        value, filesystem_root, code, test_filesystem=test_filesystem,
    )
    try:
        current = os.fstat(fd)
        if _identity(current) != _identity(expected):
            _fail(code)
    finally:
        os.close(fd)


def _read_secret_digest(path: str, filesystem_root: Path, *,
                        test_filesystem: bool = False) -> tuple[str, os.stat_result]:
    """Read a secret using a no-follow descriptor walk; never expose its bytes."""
    if not _supports_dirfd_nofollow() and test_filesystem:
        digest, info = _read_regular_digest_test(
            filesystem_root.joinpath(*_canonical_abs(path, "A22N_CANONICAL_SECRET_FILE_UNSAFE").lstrip("/").split("/")),
            "A22N_CANONICAL_SECRET_FILE_UNSAFE",
        )
        _verify_path_still_names(path, filesystem_root, info,
                                 "A22N_CANONICAL_SECRET_FILE_UNSAFE", test_filesystem=True)
        return digest, info
    fd, _info, _mapped = _open_host_path(
        path, filesystem_root, "A22N_CANONICAL_SECRET_FILE_UNSAFE",
        test_filesystem=test_filesystem,
    )
    try:
        digest, info = _hash_regular_fd(fd, "A22N_CANONICAL_SECRET_FILE_UNSAFE")
    finally:
        os.close(fd)
    _verify_path_still_names(path, filesystem_root, info,
                             "A22N_CANONICAL_SECRET_FILE_UNSAFE", test_filesystem=test_filesystem)
    return digest, info


def _read_regular_digest_test(path: Path, code: str) -> tuple[str, os.stat_result]:
    """Path-based digest helper available only to isolated synthetic tests."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        _fail(code)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            _fail(code)
        digest = hashlib.sha256()
        while chunk := os.read(fd, 1024 * 1024):
            digest.update(chunk)
        after = os.fstat(fd)
        current_path = os.stat(path, follow_symlinks=False)
        if (stat.S_ISLNK(current_path.st_mode)
                or (before.st_dev, before.st_ino, before.st_mode, before.st_size,
                    before.st_mtime_ns, before.st_ctime_ns)
                != (after.st_dev, after.st_ino, after.st_mode, after.st_size,
                    after.st_mtime_ns, after.st_ctime_ns)
                or (after.st_dev, after.st_ino, after.st_mode, after.st_size)
                != (current_path.st_dev, current_path.st_ino, current_path.st_mode,
                    current_path.st_size)):
            _fail(code)
        return digest.hexdigest(), after
    except OSError:
        _fail(code)
    finally:
        os.close(fd)


def _bind_source_digest(value: str, filesystem_root: Path, *,
                        test_filesystem: bool = False) -> str:
    """Hash a bind source as a file or deterministic, symlink-free directory tree.

    The digest covers relative path, entry type, POSIX permission bits and the
    SHA-256 of every regular file. Special files and symlink components fail.
    """
    if not _supports_dirfd_nofollow() and test_filesystem:
        return _bind_source_digest_test(value, filesystem_root)
    if not _supports_dirfd_nofollow():
        _fail("A22N_CANONICAL_SECURE_OPEN_UNAVAILABLE")
    root_fd, root_info, _mapped = _open_host_path(
        value, filesystem_root, "A22N_CANONICAL_BIND_SOURCE_UNSAFE",
        test_filesystem=test_filesystem,
    )
    entries: list[dict[str, Any]] = []
    try:
        def visit(fd: int, relative: str) -> None:
            before = os.fstat(fd)
            mode = stat.S_IMODE(before.st_mode)
            if stat.S_ISREG(before.st_mode):
                digest, after = _hash_regular_fd(fd, "A22N_CANONICAL_BIND_SOURCE_UNSAFE")
                if (before.st_dev, before.st_ino, before.st_mode, before.st_size) != (
                    after.st_dev, after.st_ino, after.st_mode, after.st_size
                ):
                    _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
                entries.append({"path": relative, "type": "file", "mode": mode, "sha256": digest})
                return
            if not stat.S_ISDIR(before.st_mode):
                _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
            entries.append({"path": relative, "type": "directory", "mode": mode})
            try:
                names = sorted(os.listdir(fd))
            except OSError:
                _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
            for name in names:
                if name in {".", ".."} or "/" in name or "\\" in name or "\x00" in name:
                    _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
                try:
                    child_info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if stat.S_ISLNK(child_info.st_mode):
                        _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
                    flags = os.O_RDONLY | os.O_NOFOLLOW
                    if stat.S_ISDIR(child_info.st_mode):
                        flags |= os.O_DIRECTORY
                    child_fd = os.open(name, flags, dir_fd=fd)
                except (OSError, TypeError, NotImplementedError):
                    _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
                try:
                    opened = os.fstat(child_fd)
                    if (child_info.st_dev, child_info.st_ino, child_info.st_mode) != (
                        opened.st_dev, opened.st_ino, opened.st_mode
                    ):
                        _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
                    child_relative = f"{relative}/{name}" if relative != "." else name
                    visit(child_fd, child_relative)
                    current = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if (opened.st_dev, opened.st_ino, opened.st_mode) != (
                        current.st_dev, current.st_ino, current.st_mode
                    ):
                        _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
                finally:
                    os.close(child_fd)
            after = os.fstat(fd)
            try:
                names_after = sorted(os.listdir(fd))
            except OSError:
                _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
            if (names != names_after
                    or (before.st_dev, before.st_ino, before.st_mode, before.st_mtime_ns, before.st_ctime_ns)
                    != (after.st_dev, after.st_ino, after.st_mode, after.st_mtime_ns, after.st_ctime_ns)):
                _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")

        visit(root_fd, ".")
        final_root = os.fstat(root_fd)
        if (root_info.st_dev, root_info.st_ino, root_info.st_mode) != (
            final_root.st_dev, final_root.st_ino, final_root.st_mode
        ):
            _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
    finally:
        os.close(root_fd)
    _verify_path_still_names(value, filesystem_root, root_info,
                             "A22N_CANONICAL_BIND_SOURCE_UNSAFE", test_filesystem=test_filesystem)
    payload = json.dumps(sorted(entries, key=lambda row: row["path"]), sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _bind_source_digest_test(value: str, filesystem_root: Path) -> str:
    """Path-based digest fallback for explicit synthetic tests only."""
    source, _resolved = _host_path_test(value, filesystem_root, "A22N_CANONICAL_BIND_SOURCE_UNSAFE")
    root_before = source.lstat()
    entries: list[dict[str, Any]] = []

    def visit(path: Path, relative: str) -> None:
        try:
            before = path.lstat()
            if stat.S_ISLNK(before.st_mode):
                _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
            mode = stat.S_IMODE(before.st_mode)
            if stat.S_ISREG(before.st_mode):
                digest, after = _read_regular_digest_test(path, "A22N_CANONICAL_BIND_SOURCE_UNSAFE")
                if (before.st_dev, before.st_ino, before.st_mode, before.st_size) != (
                    after.st_dev, after.st_ino, after.st_mode, after.st_size
                ):
                    _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
                entries.append({"path": relative, "type": "file", "mode": mode, "sha256": digest})
                return
            if not stat.S_ISDIR(before.st_mode):
                _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
            entries.append({"path": relative, "type": "directory", "mode": mode})
            names = sorted(entry.name for entry in os.scandir(path))
            for name in names:
                if name in {".", ".."} or "/" in name or "\\" in name:
                    _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
                visit(path / name, f"{relative}/{name}" if relative != "." else name)
            after = path.lstat()
            if (names != sorted(entry.name for entry in os.scandir(path))
                    or (before.st_dev, before.st_ino, before.st_mode, before.st_mtime_ns, before.st_ctime_ns)
                    != (after.st_dev, after.st_ino, after.st_mode, after.st_mtime_ns, after.st_ctime_ns)):
                _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
        except OSError:
            _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")

    visit(source, ".")
    final = source.lstat()
    if _identity(final) != _identity(root_before):
        _fail("A22N_CANONICAL_BIND_SOURCE_UNSAFE")
    payload = json.dumps(sorted(entries, key=lambda row: row["path"]), sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _duration_ms(value: Any) -> int | None:
    if value is None:
        return None
    if type(value) is int and value >= 0:
        return value
    if not isinstance(value, str):
        _fail("A22N_CANONICAL_DURATION_INVALID")
    match = re.fullmatch(r"([0-9]+)(ms|s|m|h)", value)
    if not match:
        _fail("A22N_CANONICAL_DURATION_INVALID")
    unit = {"ms": 1, "s": 1000, "m": 60_000, "h": 3_600_000}[match.group(2)]
    return int(match.group(1)) * unit


def _bytes(value: Any) -> int:
    if type(value) is int and value > 0:
        return value
    if not isinstance(value, str):
        _fail("A22N_CANONICAL_RESOURCE_INVALID")
    match = re.fullmatch(r"([1-9][0-9]*)(B|K|KB|M|MB|G|GB|T|TB)", value.upper())
    if not match:
        _fail("A22N_CANONICAL_RESOURCE_INVALID")
    return int(match.group(1)) * {"B": 1, "K": 1024, "KB": 1024, "M": 1024**2,
                                 "MB": 1024**2, "G": 1024**3, "GB": 1024**3,
                                 "T": 1024**4, "TB": 1024**4}[match.group(2)]


def _cpu_millis(value: Any) -> int:
    if type(value) not in (str, int, float):
        _fail("A22N_CANONICAL_RESOURCE_INVALID")
    try:
        number = float(value)
    except (ValueError, OverflowError):
        _fail("A22N_CANONICAL_RESOURCE_INVALID")
    if not math.isfinite(number) or number <= 0 or not math.isclose(number * 1000, round(number * 1000), abs_tol=1e-8):
        _fail("A22N_CANONICAL_RESOURCE_INVALID")
    return round(number * 1000)


def _resources(service: dict[str, Any]) -> dict[str, Any]:
    limits = service.get("deploy", {}).get("resources", {}).get("limits", {})
    raw_cpu_values = [service.get("cpus"), limits.get("cpus")]
    raw_mem_values = [service.get("mem_limit"), limits.get("memory")]
    raw_pid_values = [service.get("pids_limit"), limits.get("pids")]

    def unique_nonempty(values, convert):
        results = [convert(value) for value in values if value is not None]
        if not results or len(set(results)) != 1:
            _fail("A22N_CANONICAL_RESOURCE_LIMIT_MISSING_OR_CONFLICTING")
        return results[0]

    cpu = unique_nonempty(raw_cpu_values, _cpu_millis)
    memory = unique_nonempty(raw_mem_values, _bytes)
    pids = unique_nonempty(raw_pid_values, lambda value: value if type(value) is int and value > 0 else _fail("A22N_CANONICAL_RESOURCE_INVALID"))
    swap_values = [service.get("memswap_limit"), limits.get("memory_swap")]
    swaps = [ _bytes(value) for value in swap_values if value is not None ]
    if not swaps:
        _fail("A22N_CANONICAL_RESOURCE_SWAP_LIMIT_REQUIRED")
    if len(set(swaps)) > 1:
        _fail("A22N_CANONICAL_RESOURCE_LIMIT_CONFLICTING")
    return {"cpu_millis": cpu, "memory_bytes": memory,
            "memory_swap_bytes": swaps[0] if swaps else None, "pids_limit": pids}


def _environment(raw: Any, allowlist: list[str]) -> dict[str, str]:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict) or set(raw) - set(allowlist):
        _fail("A22N_CANONICAL_ENVIRONMENT_NOT_ALLOWLISTED")
    result = {}
    for key, value in raw.items():
        if not isinstance(value, str) or INLINE_SECRET.search(value):
            _fail("A22N_CANONICAL_INLINE_SECRET_FORBIDDEN")
        if SECRET_KEY.search(key) and not key.endswith("_FILE"):
            _fail("A22N_CANONICAL_INLINE_SECRET_FORBIDDEN")
        if key.endswith("_FILE") and not (value.startswith("/run/secrets/") or value.startswith("/etc/")):
            _fail("A22N_CANONICAL_SECRET_FILE_REF_INVALID")
        result[key] = value
    return dict(sorted(result.items()))


def _dependencies(raw: Any) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        _fail("A22N_CANONICAL_DEPENDS_ON_INVALID")
    result = {}
    for name, spec in raw.items():
        if not SAFE_NAME.fullmatch(name):
            _fail("A22N_CANONICAL_DEPENDS_ON_INVALID")
        if isinstance(spec, str):
            spec = {"condition": spec}
        if not isinstance(spec, dict) or set(spec) - {"condition", "restart", "required"}:
            _fail("A22N_CANONICAL_DEPENDS_ON_INVALID")
        condition = spec.get("condition", "service_started")
        if condition not in {"service_started", "service_healthy", "service_completed_successfully"}:
            _fail("A22N_CANONICAL_DEPENDS_ON_INVALID")
        result[name] = {"condition": condition, "restart": spec.get("restart", False),
                        "required": spec.get("required", True)}
        if type(result[name]["restart"]) is not bool or type(result[name]["required"]) is not bool:
            _fail("A22N_CANONICAL_DEPENDS_ON_INVALID")
    return dict(sorted(result.items()))


def _healthcheck(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {"test", "interval", "timeout", "retries", "start_period", "start_interval", "disable"}:
        _fail("A22N_CANONICAL_HEALTHCHECK_INVALID")
    test = raw.get("test")
    if not isinstance(test, list) or not test or any(not isinstance(item, str) for item in test):
        _fail("A22N_CANONICAL_HEALTHCHECK_INVALID")
    retries = raw.get("retries")
    if retries is not None and (type(retries) is not int or retries < 1):
        _fail("A22N_CANONICAL_HEALTHCHECK_INVALID")
    disable = raw.get("disable", False)
    if type(disable) is not bool:
        _fail("A22N_CANONICAL_HEALTHCHECK_INVALID")
    return {"test": test, "interval_ms": _duration_ms(raw.get("interval")),
            "timeout_ms": _duration_ms(raw.get("timeout")), "retries": retries,
            "start_period_ms": _duration_ms(raw.get("start_period")),
            "start_interval_ms": _duration_ms(raw.get("start_interval")), "disable": disable}


def _tmpfs(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        _fail("A22N_CANONICAL_TMPFS_INVALID")
    result = []
    for item in raw:
        if not isinstance(item, str):
            _fail("A22N_CANONICAL_TMPFS_INVALID")
        target, separator, options_text = item.partition(":")
        target = _canonical_abs(target, "A22N_CANONICAL_TMPFS_INVALID")
        options = {}
        flags = set()
        if separator:
            for token in options_text.split(","):
                if token in {"rw", "ro", "nosuid", "nodev", "noexec"}:
                    if token in flags:
                        _fail("A22N_CANONICAL_TMPFS_INVALID")
                    flags.add(token)
                else:
                    key, eq, value = token.partition("=")
                    if not eq or not value or key not in {"uid", "gid", "mode", "size"} or key in options:
                        _fail("A22N_CANONICAL_TMPFS_INVALID")
                    options[key] = value
        if "size" not in options:
            _fail("A22N_CANONICAL_TMPFS_SIZE_REQUIRED")
        size = _bytes(options["size"])
        mode = int(options.get("mode", "1777"), 8) if re.fullmatch(r"[0-7]{3,4}", options.get("mode", "1777")) else -1
        uid, gid = options.get("uid", "0"), options.get("gid", "0")
        if mode < 0 or not uid.isdigit() or not gid.isdigit() or ("ro" in flags and "rw" in flags):
            _fail("A22N_CANONICAL_TMPFS_INVALID")
        result.append({"type": "tmpfs", "target": target, "size_bytes": size, "mode": mode,
                       "uid": int(uid), "gid": int(gid), "read_only": "ro" in flags})
    return sorted(result, key=lambda value: value["target"])


def _mounts(raw: Any, roots: list[str], volumes: dict[str, Any], expected_mounts: list[dict[str, Any]],
            filesystem_root: Path, *, test_filesystem: bool = False) -> list[dict[str, Any]]:
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        _fail("A22N_CANONICAL_MOUNT_INVALID")
    expected_sources = {(item.get("type"), item.get("source"), item.get("target")): item for item in expected_mounts}
    result = []
    noncanonical = False
    for mount in raw:
        if not isinstance(mount, dict):
            _fail("A22N_CANONICAL_MOUNT_INVALID")
        kind = mount.get("type")
        source = mount.get("source")
        target_raw = mount.get("target")
        if not isinstance(target_raw, str):
            _fail("A22N_CANONICAL_MOUNT_INVALID")
        components = [part for part in target_raw.split("/") if part]
        if not target_raw.startswith("/") or any(part in {".", ".."} for part in target_raw.split("/")) or "\\" in target_raw:
            _fail("A22N_CANONICAL_MOUNT_TARGET_UNSAFE")
        target = "/" + "/".join(components)
        if target == "/":
            _fail("A22N_CANONICAL_MOUNT_TARGET_UNSAFE")
        noncanonical |= target != target_raw
        read_only = mount.get("read_only", False)
        if type(read_only) is not bool:
            _fail("A22N_CANONICAL_MOUNT_INVALID")
        key = (kind, source, target)
        expected = expected_sources.get(key)
        if expected is None:
            _fail("A22N_CANONICAL_MOUNT_NOT_PINNED")
        if kind == "bind":
            canonical_source = _canonical_abs(source, "A22N_CANONICAL_BIND_SOURCE_UNSAFE")
            if not any(canonical_source == root or canonical_source.startswith(root.rstrip("/") + "/") for root in roots):
                _fail("A22N_CANONICAL_BIND_SOURCE_OUTSIDE_ROOT")
            source_digest = _bind_source_digest(
                canonical_source, filesystem_root, test_filesystem=test_filesystem
            )
            if source_digest != expected["source_sha256"]:
                _fail("A22N_CANONICAL_BIND_CONTENT_HASH_MISMATCH")
            bind = mount.get("bind", {})
            if not isinstance(bind, dict) or bind.get("create_host_path") is not False:
                _fail("A22N_CANONICAL_BIND_CREATE_PATH_FORBIDDEN")
            propagation = bind.get("propagation", "rprivate")
            if set(bind) - {"create_host_path", "propagation"} or propagation not in {"rprivate", "private", "rslave", "slave"}:
                _fail("A22N_CANONICAL_BIND_OPTIONS_INVALID")
            result.append({"type": "bind", "source": canonical_source, "target": target, "read_only": read_only,
                           "create_host_path": False, "propagation": propagation,
                           "source_sha256": source_digest})
        elif kind == "volume":
            if not isinstance(source, str) or source not in volumes:
                _fail("A22N_CANONICAL_VOLUME_NOT_PINNED")
            spec = mount.get("volume", {})
            if not isinstance(spec, dict) or set(spec) - {"nocopy"}:
                _fail("A22N_CANONICAL_VOLUME_OPTIONS_INVALID")
            result.append({"type": "volume", "source": source, "target": target, "read_only": read_only,
                           "nocopy": spec.get("nocopy", False)})
        else:
            _fail("A22N_CANONICAL_MOUNT_TYPE_UNSUPPORTED")
    targets = [entry["target"] for entry in result]
    if len(set(targets)) != len(targets):
        _fail("A22N_CANONICAL_MOUNT_DUPLICATE_TARGET")
    if noncanonical:
        _fail("A22N_CANONICAL_MOUNT_TARGET_NONCANONICAL")
    for target in targets:
        if any(other.startswith(target.rstrip("/") + "/") or target.startswith(other.rstrip("/") + "/")
               for other in targets if other != target):
            _fail("A22N_CANONICAL_MOUNT_TARGET_OVERLAP")
    return sorted(result, key=lambda entry: (entry["target"], entry["type"], entry.get("source", "")))


def _network_definitions(raw: Any, lock: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict) or set(raw) != set(lock):
        _fail("A22N_CANONICAL_NETWORK_INVENTORY_MISMATCH")
    result = {}
    for name, definition in raw.items():
        pinned = lock[name]
        if not isinstance(definition, dict):
            _fail("A22N_CANONICAL_NETWORK_INVALID")
        external = definition.get("external", False)
        if isinstance(external, dict):
            ext_name = external.get("name") or definition.get("name")
            ext_flag = True
        else:
            ext_name = definition.get("name")
            ext_flag = external is True
        driver = definition.get("driver")
        internal = definition.get("internal", False)
        if ext_flag or pinned["external"]:
            # This builder has no independent runtime inspection input for an
            # externally managed network, so it cannot establish its privacy.
            _fail("A22N_CANONICAL_EXTERNAL_NETWORK_INSPECTION_REQUIRED")
        if driver not in (None, "bridge") or pinned["driver"] not in (None, "bridge"):
            _fail("A22N_CANONICAL_NETWORK_DRIVER_FORBIDDEN")
        if type(internal) is not bool or ext_flag != pinned["external"] or driver != pinned["driver"]:
            _fail("A22N_CANONICAL_NETWORK_POLICY_MISMATCH")
        if internal != pinned["internal"] or definition.get("name") != pinned["name"]:
            _fail("A22N_CANONICAL_NETWORK_POLICY_MISMATCH")
        ipam = definition.get("ipam", {}) or {}
        config = ipam.get("config", []) if isinstance(ipam, dict) else None
        if not isinstance(config, list):
            _fail("A22N_CANONICAL_NETWORK_IPAM_INVALID")
        if set(ipam) - {"config"} or any(not isinstance(item, dict) or set(item) != {"subnet"} for item in config):
            _fail("A22N_CANONICAL_NETWORK_IPAM_UNSUPPORTED")
        subnets = sorted(item.get("subnet") for item in config if isinstance(item, dict) and isinstance(item.get("subnet"), str))
        if len(subnets) != len(config) or subnets != sorted(pinned["ipam_subnets"]):
            _fail("A22N_CANONICAL_NETWORK_IPAM_MISMATCH")
        for subnet in subnets:
            try:
                ipaddress.ip_network(subnet, strict=True)
            except ValueError as exc:
                raise CanonicalPrestartError("A22N_CANONICAL_NETWORK_IPAM_INVALID") from exc
        if set(definition) - {"driver", "internal", "external", "name", "ipam"}:
            _fail("A22N_CANONICAL_NETWORK_FIELD_UNSUPPORTED")
        result[name] = {"driver": driver, "internal": internal, "external": ext_flag,
                        "name": ext_name, "ipam_subnets": subnets,
                        "external_expected_internal": pinned["external_expected_internal"]}
    return result


def _volume_definitions(raw: Any, lock: dict[str, Any], instance_id: str) -> dict[str, Any]:
    if not isinstance(instance_id, str) or not INSTANCE_ID.fullmatch(instance_id):
        _fail("A22N_CANONICAL_INSTANCE_ID_INVALID")
    if not isinstance(raw, dict) or set(raw) != set(lock):
        _fail("A22N_CANONICAL_VOLUME_INVENTORY_MISMATCH")
    result = {}
    for name, definition in raw.items():
        if not isinstance(definition, dict):
            _fail("A22N_CANONICAL_VOLUME_POLICY_MISMATCH")
        external = definition.get("external", False)
        if isinstance(external, dict):
            ext_name = external.get("name") or definition.get("name")
            ext_flag = True
        else:
            ext_name = definition.get("name")
            ext_flag = external is True
        driver = definition.get("driver")
        options = definition.get("driver_opts", {}) or {}
        if not isinstance(options, dict) or any(not isinstance(key, str) or not isinstance(value, str)
                                                for key, value in options.items()):
            _fail("A22N_CANONICAL_VOLUME_POLICY_MISMATCH")
        if set(definition) - {"name", "driver", "external", "driver_opts", "labels"}:
            _fail("A22N_CANONICAL_VOLUME_POLICY_MISMATCH")
        if definition.get("labels") not in (None, {}):
            _fail("A22N_CANONICAL_VOLUME_POLICY_MISMATCH")
        value = {"name": ext_name, "driver": driver, "external": ext_flag, "options": options}
        if ext_flag or driver not in (None, "local") or options:
            _fail("A22N_CANONICAL_HOST_BACKED_VOLUME_FORBIDDEN")
        if ext_name is not None and ext_name != f"{instance_id}_{name}":
            _fail("A22N_CANONICAL_VOLUME_NAME_NOT_INSTANCE_SCOPED")
        if value != lock[name]:
            _fail("A22N_CANONICAL_VOLUME_POLICY_MISMATCH")
        result[name] = value
    return result


def _attachments(raw: Any, networks: dict[str, Any]) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if isinstance(raw, list):
        raw = {name: {} for name in raw}
    if not isinstance(raw, dict):
        _fail("A22N_CANONICAL_NETWORK_ATTACHMENT_INVALID")
    result = []
    for name, config in raw.items():
        if name not in networks or not isinstance(config, dict):
            _fail("A22N_CANONICAL_NETWORK_ATTACHMENT_INVALID")
        if set(config) - {"aliases", "ipv4_address", "ipv6_address"}:
            _fail("A22N_CANONICAL_NETWORK_ATTACHMENT_INVALID")
        aliases = config.get("aliases", [])
        if not isinstance(aliases, list) or any(not isinstance(alias, str) or not SAFE_NAME.fullmatch(alias) for alias in aliases):
            _fail("A22N_CANONICAL_NETWORK_ATTACHMENT_INVALID")
        for key in ("ipv4_address", "ipv6_address"):
            addr = config.get(key)
            if addr is not None:
                try:
                    ipaddress.ip_address(addr)
                except ValueError as exc:
                    raise CanonicalPrestartError("A22N_CANONICAL_NETWORK_ATTACHMENT_INVALID") from exc
                subnets = networks[name]["ipam_subnets"]
                if subnets and not any(ipaddress.ip_address(addr) in ipaddress.ip_network(subnet)
                                       for subnet in subnets if ipaddress.ip_network(subnet).version == ipaddress.ip_address(addr).version):
                    _fail("A22N_CANONICAL_NETWORK_ATTACHMENT_OUTSIDE_SUBNET")
        result.append({"name": name, "aliases": sorted(set(aliases)),
                       "ipv4_address": config.get("ipv4_address"), "ipv6_address": config.get("ipv6_address")})
    return sorted(result, key=lambda entry: entry["name"])


def _secret_refs(raw: Any, top: dict[str, Any], lock_refs: dict[str, str],
                 lock_policy: dict[str, Any], filesystem_root: Path,
                 instance_id: str, protected_root_policy: dict[str, Any], *,
                 test_filesystem: bool = False) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        _fail("A22N_CANONICAL_SECRET_REF_INVALID")
    result = []
    instance_root = f"/srv/max-postiz-e1/{instance_id}"
    secrets_root = instance_root + "/secrets"
    directory_infos = []
    try:
        for directory in ("/srv/max-postiz-e1", instance_root, secrets_root):
            if not _supports_dirfd_nofollow() and test_filesystem:
                path, _resolved = _host_path_test(
                    directory, filesystem_root, "A22N_CANONICAL_SECRET_FILE_UNSAFE"
                )
                info = path.stat()
                directory_infos.append((info, path))
                continue
            fd, info, mapped = _open_host_path(
                directory, filesystem_root, "A22N_CANONICAL_SECRET_FILE_UNSAFE",
                test_filesystem=test_filesystem,
            )
            try:
                opened_info = os.fstat(fd)
                if (opened_info.st_dev, opened_info.st_ino, opened_info.st_mode) != (
                    info.st_dev, info.st_ino, info.st_mode
                ):
                    _fail("A22N_CANONICAL_SECRET_FILE_UNSAFE")
                directory_infos.append((opened_info, mapped))
            finally:
                os.close(fd)
    except OSError:
        _fail("A22N_CANONICAL_SECRET_FILE_UNSAFE")
    (protected_parent_info, protected_parent_path), (instance_info, instance_path), (secrets_info, secrets_path) = directory_infos
    parent_uid, parent_gid, parent_mode = _file_metadata(protected_parent_info, protected_parent_path)
    instance_uid, instance_gid, instance_mode = _file_metadata(instance_info, instance_path)
    secrets_uid, secrets_gid, secrets_mode = _file_metadata(secrets_info, secrets_path)
    if (not stat.S_ISDIR(protected_parent_info.st_mode)
            or protected_root_policy != {"uid": parent_uid, "gid": parent_gid}
            or parent_mode & 0o022
            or not stat.S_ISDIR(instance_info.st_mode) or not stat.S_ISDIR(secrets_info.st_mode)
            or instance_mode != 0o700 or secrets_mode != 0o700
            or instance_uid != secrets_uid or instance_gid != secrets_gid):
        _fail("A22N_CANONICAL_SECRET_ROOT_UNPROTECTED")
    for item in raw:
        if isinstance(item, str):
            source = item
            target, uid, gid, mode = item, "0", "0", 0o444
        elif isinstance(item, dict):
            if set(item) - {"source", "target", "uid", "gid", "mode"}:
                _fail("A22N_CANONICAL_SECRET_REF_INVALID")
            source = item.get("source")
            target = item.get("target", source)
            uid, gid, mode = item.get("uid", "0"), item.get("gid", "0"), item.get("mode", 0o444)
        else:
            _fail("A22N_CANONICAL_SECRET_REF_INVALID")
        source_def = top.get(source)
        if not isinstance(source, str) or not isinstance(target, str) or not isinstance(source_def, dict):
            _fail("A22N_CANONICAL_SECRET_REF_INVALID")
        file_ref = source_def.get("file")
        if (not isinstance(file_ref, str) or not file_ref.startswith(secrets_root.rstrip("/") + "/")
                or source not in lock_policy or source not in lock_refs):
            _fail("A22N_CANONICAL_SECRET_FILE_UNSAFE")
        try:
            canonical_file_ref = _canonical_abs(file_ref, "A22N_CANONICAL_SECRET_FILE_UNSAFE")
        except CanonicalPrestartError:
            _fail("A22N_CANONICAL_SECRET_FILE_UNSAFE")
        if not canonical_file_ref.startswith(secrets_root.rstrip("/") + "/"):
            _fail("A22N_CANONICAL_SECRET_FILE_UNSAFE")
        if not str(target).startswith("/") or type(mode) is not int or type(uid) not in (str, int) or type(gid) not in (str, int):
            _fail("A22N_CANONICAL_SECRET_REF_INVALID")
        digest, file_info = _read_secret_digest(
            canonical_file_ref, filesystem_root, test_filesystem=test_filesystem
        )
        file_path = filesystem_root.joinpath(*canonical_file_ref.lstrip("/").split("/"))
        file_uid, file_gid, file_mode = _file_metadata(file_info, file_path)
        pinned_policy = lock_policy[source]
        if digest != lock_refs[source]:
            _fail("A22N_CANONICAL_SECRET_CONTENT_HASH_MISMATCH")
        if (file_uid != instance_uid or file_gid != instance_gid
                or file_mode not in {0o400, 0o600}
                or pinned_policy != {"uid": file_uid, "gid": file_gid, "mode": file_mode}):
            _fail("A22N_CANONICAL_SECRET_FILE_POLICY_MISMATCH")
        result.append({"source": source, "target": target, "uid": str(uid), "gid": str(gid),
                       "mode": mode, "file_ref_sha256": digest})
    return sorted(result, key=lambda entry: (entry["source"], entry["target"]))


def expected_news_control_roles(project: str) -> dict[str, str]:
    roles = {"profile-api": "profile_api"}
    if project == "a22n-vm113-news-audit":
        roles.update({"news-poll-worker": "ingestion", "news-prepare": "prepare_worker"})
    return roles


def _normal_service(name: str, raw: dict[str, Any], pin: dict[str, Any], *, networks: dict[str, Any], volumes: dict[str, Any], secrets: dict[str, Any], lock: dict[str, Any], filesystem_root: Path, instance_id: str, test_filesystem: bool) -> dict[str, Any]:
    unknown = set(raw) - SUPPORTED_SERVICE_KEYS
    if unknown:
        _fail("A22N_CANONICAL_SERVICE_FIELD_UNSUPPORTED")
    if "build" in raw or "extends" in raw:
        _fail("A22N_CANONICAL_BUILD_OR_EXTENDS_FORBIDDEN")
    ref = raw.get("image")
    match = PINNED_REF.fullmatch(ref) if isinstance(ref, str) else None
    direct_vm113_image = lock["project_name"] == "a22n-vm113-news-audit" and ref == pin.get("image_id")
    if (not match and not direct_vm113_image) or ref != pin["image_ref"]:
        _fail("A22N_CANONICAL_IMAGE_PIN_MISMATCH")
    if not isinstance(pin.get("image_id"), str) or not PINNED_IMAGE_ID.fullmatch(pin["image_id"]):
        _fail("A22N_CANONICAL_IMAGE_ID_INVALID")
    allowlist = pin["environment_allowlist"]
    env = _environment(raw.get("environment"), allowlist)
    deps = _dependencies(raw.get("depends_on"))
    health = _healthcheck(raw.get("healthcheck"))
    mounts = _mounts(raw.get("volumes"), lock["allowed_bind_roots"], volumes,
                     pin["effective_config"]["mounts"], filesystem_root,
                     test_filesystem=test_filesystem)
    mounts += _tmpfs(raw.get("tmpfs"))
    mounts = sorted(mounts, key=lambda item: (item["target"], item["type"], item.get("source", "")))
    attach = _attachments(raw.get("networks"), networks)
    network_mode = raw.get("network_mode")
    if network_mode is not None:
        if network_mode == "none":
            if attach:
                _fail("A22N_CANONICAL_NETWORK_MODE_CONFLICT")
        elif isinstance(network_mode, str) and network_mode.startswith("service:"):
            # The former candidate shared the worker namespace, inheriting its
            # DB/control routes. Isolated NEWS RU now uses explicit opencode_rpc
            # attachments; do not normalize the historical topology as safe.
            _fail("A22N_CANONICAL_SERVICE_NAMESPACE_SHARING_FORBIDDEN")
        else:
            _fail("A22N_CANONICAL_NETWORK_MODE_FORBIDDEN")
    resources = _resources(raw)
    ports = raw.get("ports", [])
    if ports != []:
        _fail("A22N_CANONICAL_PUBLISHED_PORT_FORBIDDEN")
    expose = raw.get("expose", [])
    if not isinstance(expose, list) or any(not str(value).isdigit() or not 1 <= int(value) <= 65535 for value in expose):
        _fail("A22N_CANONICAL_EXPOSE_INVALID")
    read_only = raw.get("read_only")
    user = raw.get("user", pin["effective_config"]["user"])
    if read_only is not True or not _is_nonroot_uid_gid(user):
        _fail("A22N_CANONICAL_HARDENING_REQUIRED")
    if raw.get("privileged", False) is not False or raw.get("cap_drop") != ["ALL"] or raw.get("cap_add", []) != [] or raw.get("devices", []) != []:
        _fail("A22N_CANONICAL_CAPABILITY_OR_DEVICE_UNSAFE")
    security_opts = raw.get("security_opt", [])
    if security_opts != ["no-new-privileges:true"]:
        _fail("A22N_CANONICAL_SECURITY_OPT_UNSAFE")
    for key in ("pid", "ipc", "uts", "cgroup"):
        if raw.get(key, "private") not in (None, "private"):
            _fail("A22N_CANONICAL_HOST_NAMESPACE_FORBIDDEN")
    mode = raw.get("network_mode")
    if mode and mode != "none":
        _fail("A22N_CANONICAL_NETWORK_MODE_FORBIDDEN")
    sec_top = secrets
    secret_refs = _secret_refs(raw.get("secrets"), sec_top, lock["secret_file_refs"],
                               lock["secret_file_policy"], filesystem_root, instance_id,
                               lock["protected_root_policy"], test_filesystem=test_filesystem)
    config = {
        "entrypoint": raw.get("entrypoint", pin["effective_config"]["entrypoint"]),
        "command": raw.get("command", pin["effective_config"]["command"]),
        "user": user,
        "working_dir": raw.get("working_dir", pin["effective_config"]["working_dir"]),
        "hostname": raw.get("hostname", pin["effective_config"]["hostname"]),
        "domainname": raw.get("domainname", pin["effective_config"]["domainname"]),
        "platform": raw.get("platform", pin["effective_config"]["platform"]),
        "environment": env, "secrets": secret_refs, "depends_on": deps,
        "lifecycle": {"init": raw.get("init", False), "pull_policy": raw.get("pull_policy", "missing"),
                      "restart": raw.get("restart", "no"), "stop_grace_period_ms": _duration_ms(raw.get("stop_grace_period"))},
        "healthcheck": health if health is not None else pin["effective_config"]["healthcheck"],
        "resources": resources,
        "security": {"read_only": True, "user": user, "privileged": False, "cap_drop": ["ALL"],
                     "cap_add": [], "devices": [], "security_opt": sorted(security_opts),
                     "pid_mode": "private",
                     "ipc_mode": "private", "uts_mode": "private", "cgroup_mode": "private"},
        "mounts": mounts, "networks": attach, "network_mode": mode, "ports": [], "expose": sorted({int(value) for value in expose}),
        "labels": raw.get("labels", {}) if isinstance(raw.get("labels", {}), dict) else _fail("A22N_CANONICAL_LABELS_INVALID"),
        "logging": raw.get("logging"), "sysctls": raw.get("sysctls", {}), "group_add": raw.get("group_add", []),
        "runtime": raw.get("runtime"), "ulimits": raw.get("ulimits", {}),
        "oom_kill_disable": raw.get("oom_kill_disable"), "oom_score_adj": raw.get("oom_score_adj"),
        "shm_size_bytes": _bytes(raw["shm_size"]) if raw.get("shm_size") is not None else None,
    }
    # Configuration values are checked against the reviewed lock but never copied
    # into the output candidate. Secret file paths are replaced with their hashes.
    if config != pin["effective_config"]:
        _fail("A22N_CANONICAL_EFFECTIVE_CONFIG_MISMATCH")
    return config


def _build_candidate_impl(compose: dict[str, Any], bindings: dict[str, Any], lock: dict[str, Any],
                          manifest: dict[str, Any], *, filesystem_root: Path = Path("/"),
                          test_filesystem: bool = False,
                          external_network_proof: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build a candidate-only artifact, optionally using internally verified control evidence."""
    if not isinstance(manifest, dict) or manifest.get("status") != "complete":
        _fail("A22N_CANONICAL_FULL_STACK_INPUTS_INCOMPLETE")
    _validate_lock(lock)
    if not isinstance(lock.get("instance_id"), str) or not INSTANCE_ID.fullmatch(lock["instance_id"]):
        _fail("A22N_CANONICAL_INSTANCE_ID_INVALID")
    if (manifest.get("agent_version") != "0.15.28"
            or manifest.get("missing_production_services")
            or manifest.get("missing_production_pins")
            or not isinstance(manifest.get("compose_inputs_in_merge_order"), list)
            or not isinstance(manifest.get("service_roles"), dict)):
        _fail("A22N_CANONICAL_MANIFEST_INCOMPLETE")
    if (manifest["service_roles"] != lock["roles"]
            or manifest["compose_inputs_in_merge_order"] != lock["compose_inputs"]):
        _fail("A22N_CANONICAL_MANIFEST_LOCK_MISMATCH")
    if lock["manifest_sha256"] != _manifest_hash(manifest):
        _fail("A22N_CANONICAL_MANIFEST_HASH_MISMATCH")
    if not isinstance(compose, dict) or set(compose) - {"name", "services", "networks", "volumes", "secrets"}:
        _fail("A22N_CANONICAL_COMPOSE_INVALID")
    if compose.get("name") != lock["project_name"] or _sha(compose) != lock["canonical_compose_sha256"]:
        _fail("A22N_CANONICAL_COMPOSE_HASH_MISMATCH")
    services = compose.get("services")
    if not isinstance(services, dict) or set(services) != set(lock["services"]):
        _fail("A22N_CANONICAL_SERVICE_INVENTORY_MISMATCH")
    if (not isinstance(bindings, dict) or bindings.get("schema_version") != 1
            or bindings.get("instance_id") != lock["instance_id"] or bindings.get("services") != lock["roles"]):
        _fail("A22N_CANONICAL_ROLE_BINDINGS_MISMATCH")
    external_bindings = lock.get("external_network_bindings", {})
    if not isinstance(external_bindings, dict):
        _fail("A22N_CANONICAL_EXTERNAL_NETWORK_LOCK_INVALID")
    if external_bindings:
        if set(external_bindings) != {"control"} or external_network_proof is None:
            _fail("A22N_CANONICAL_EXTERNAL_NETWORK_INSPECTION_REQUIRED")
        binding = external_bindings["control"]
        if (not isinstance(binding, dict)
                or binding.get("owner_lock_sha256") != external_network_proof.get("owner_lock_sha256")
                or binding.get("owner_project") != external_network_proof.get("owner_project")
                or binding.get("network_name") != external_network_proof.get("network_name")
                or binding.get("driver") != "bridge"
                or binding.get("owner_external") is not False
                or binding.get("news_external") is not True
                or binding.get("expected_internal") is not True
                or binding.get("services") != sorted(expected_news_control_roles(lock["project_name"]))
                or external_network_proof.get("news_project") != lock["project_name"]
                or external_network_proof.get("news_compose_sha256") != lock["canonical_compose_sha256"]
                or external_network_proof.get("news_lock_canonical_sha256") != _sha(lock)
                or external_network_proof.get("binding_status") != "bound_candidate_only"
                or external_network_proof.get("executable") is not False
                or external_network_proof.get("plan_status") != "candidate_only"
                or not isinstance(external_network_proof.get("network_id"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", external_network_proof["network_id"])
                or any(not isinstance(external_network_proof.get(key), str)
                       or not re.fullmatch(r"[a-f0-9]{64}", external_network_proof[key])
                       for key in ("owner_lock_sha256", "policy_sha256", "news_lock_sha256",
                                   "news_lock_canonical_sha256",
                                   "precreate_receipt_sha256", "postcreate_receipt_sha256",
                                   "endpoint_identity_sha256"))):
            _fail("A22N_CANONICAL_EXTERNAL_NETWORK_BINDING_MISMATCH")
    elif external_network_proof is not None:
        _fail("A22N_CANONICAL_EXTERNAL_NETWORK_UNEXPECTED")
    expected_compose_networks = set(lock["networks"]) | set(external_bindings)
    if set(lock["roles"]) != set(services) or set(compose.get("networks", {})) != expected_compose_networks:
        _fail("A22N_CANONICAL_INVENTORY_MISMATCH")
    if not isinstance(filesystem_root, Path):
        _fail("A22N_CANONICAL_FILESYSTEM_ROOT_INVALID")
    if type(test_filesystem) is not bool:
        _fail("A22N_CANONICAL_FILESYSTEM_ROOT_INVALID")
    if not test_filesystem and filesystem_root != Path("/"):
        _fail("A22N_CANONICAL_FILESYSTEM_ROOT_INVALID")
    if not _supports_dirfd_nofollow() and not test_filesystem:
        _fail("A22N_CANONICAL_SECURE_OPEN_UNAVAILABLE")
    instance_root = f"/srv/max-postiz-e1/{lock['instance_id']}"
    for root in lock["allowed_bind_roots"]:
        if (not isinstance(root, str) or root != _canonical_abs(root, "A22N_CANONICAL_BIND_SOURCE_OUTSIDE_ROOT")
                or not (root == instance_root or root.startswith(instance_root.rstrip("/") + "/"))):
            _fail("A22N_CANONICAL_BIND_SOURCE_OUTSIDE_ROOT")
    compose_networks = compose.get("networks")
    if not isinstance(compose_networks, dict):
        _fail("A22N_CANONICAL_NETWORK_INVENTORY_MISMATCH")
    internal_network_defs = {name: value for name, value in compose_networks.items()
                             if name not in external_bindings}
    networks = _network_definitions(internal_network_defs, lock["networks"])
    external_networks = {}
    attachment_networks = dict(networks)
    if external_bindings:
        control = compose_networks.get("control")
        expected = external_bindings["control"]
        if not isinstance(control, dict) or set(control) - {"external", "name"}:
            _fail("A22N_CANONICAL_EXTERNAL_NETWORK_BINDING_MISMATCH")
        external = control.get("external")
        if isinstance(external, dict):
            if set(external) != {"name"} or external.get("name") != expected["network_name"]:
                _fail("A22N_CANONICAL_EXTERNAL_NETWORK_BINDING_MISMATCH")
        elif external is not True or control.get("name") != expected["network_name"]:
            _fail("A22N_CANONICAL_EXTERNAL_NETWORK_BINDING_MISMATCH")
        policy_network = external_network_proof.get("network")
        if (not isinstance(policy_network, dict)
                or policy_network.get("name") != expected["network_name"]
                or policy_network.get("driver") != "bridge"
                or policy_network.get("internal") is not True
                or policy_network.get("options") != {}
                or not isinstance(policy_network.get("ipam_subnets"), list)
                or not policy_network["ipam_subnets"]
                or external_network_proof.get("network_id") is None
                or external_network_proof.get("policy_sha256") is None
                or external_network_proof.get("precreate_receipt_sha256") is None
                or external_network_proof.get("postcreate_receipt_sha256") is None
                or external_network_proof.get("endpoint_identity_sha256") is None):
            _fail("A22N_CANONICAL_EXTERNAL_NETWORK_BINDING_MISMATCH")
        external_config = {
            "driver": "bridge", "internal": True, "external": True,
            "name": expected["network_name"],
            "ipam_subnets": sorted(policy_network["ipam_subnets"]),
            "external_expected_internal": True,
        }
        external_networks["control"] = {
            **external_config,
            "network_id": external_network_proof["network_id"],
            "owner_lock_sha256": external_network_proof["owner_lock_sha256"],
            "policy_sha256": external_network_proof["policy_sha256"],
            "precreate_receipt_sha256": external_network_proof["precreate_receipt_sha256"],
            "postcreate_receipt_sha256": external_network_proof["postcreate_receipt_sha256"],
            "endpoint_identity_sha256": external_network_proof["endpoint_identity_sha256"],
        }
        attachment_networks["control"] = external_config
    volumes = _volume_definitions(compose.get("volumes", {}), lock["volumes"], lock["instance_id"])
    secret_defs = compose.get("secrets", {})
    referenced = {ref["source"] for pin in lock["services"].values() for ref in pin["effective_config"]["secrets"]}
    if (not isinstance(secret_defs, dict) or set(secret_defs) != referenced
            or set(lock["secret_file_refs"]) != referenced
            or set(lock["secret_file_policy"]) != referenced):
        _fail("A22N_CANONICAL_SECRET_INVENTORY_MISMATCH")
    result_services = {}
    for name, raw in services.items():
        pin = lock["services"][name]
        if lock["roles"].get(name) != pin["role"] or not isinstance(raw, dict):
            _fail("A22N_CANONICAL_ROLE_BINDINGS_MISMATCH")
        config = _normal_service(name, raw, pin, networks=attachment_networks, volumes=volumes,
                                 secrets=secret_defs, lock=lock, filesystem_root=filesystem_root,
                                 instance_id=lock["instance_id"], test_filesystem=test_filesystem)
        result_services[name] = {
            "role": pin["role"], "image_ref": pin["image_ref"], "image_id": pin["image_id"],
            "image_config_sha256": pin["image_config_sha256"],
            "source_receipt_sha256": pin["source_receipt_sha256"],
            "build_receipt_sha256": pin["build_receipt_sha256"],
            "effective_config_sha256": _sha(config),
            "security_policy": config["security"],
            "resource_policy": config["resources"],
        }
    candidate = {
        "schema_version": 1, "plan_status": "candidate_only", "instance_id": lock["instance_id"],
        "agent_version": "0.15.28", "project_name": lock["project_name"],
        "canonical_compose_sha256": lock["canonical_compose_sha256"],
        "manifest_sha256": lock["manifest_sha256"], "services": result_services,
        "networks": networks, "volumes": {name: lock["volumes"][name] for name in sorted(volumes)},
        "provenance_note": "Hashes identify artifacts only; no signature, approval, runtime inspection, or permission to execute is implied.",
    }
    if external_networks:
        candidate["external_networks"] = external_networks
    try:
        require_news_russian_executable_plan(candidate)
    except ExecutionGateError:
        pass
    else:
        _fail("A22N_CANONICAL_EXECUTION_GATE_NOT_CLOSED")
    return candidate


def build_candidate(compose: dict[str, Any], bindings: dict[str, Any], lock: dict[str, Any],
                    manifest: dict[str, Any], *, filesystem_root: Path = Path("/"),
                    test_filesystem: bool = False) -> dict[str, Any]:
    """Build a candidate without accepting caller-supplied external-network proofs."""
    return _build_candidate_impl(
        compose, bindings, lock, manifest, filesystem_root=filesystem_root,
        test_filesystem=test_filesystem,
    )
