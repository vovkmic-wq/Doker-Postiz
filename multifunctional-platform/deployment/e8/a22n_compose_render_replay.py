"""Replay pinned, separate A22-N Compose renders without contacting Docker daemon.

The returned receipt contains only hashes, project names, ordered input paths,
and the interpolation variable names. Rendered bytes stay in memory for the
caller to compare with the owner/news locks; no rendered config or env value is
written by this module.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import stat
import subprocess
import tempfile
from typing import Any, Callable, Mapping, Sequence

import yaml
from strict_json import loads as strict_json_loads


_HEX = re.compile(r"^[a-f0-9]{64}$")
_VERSION = re.compile(r"^v?(\d+\.\d+\.\d+)$")
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
_ENV_VALUE = re.compile(r"^[A-Za-z0-9._:/@+-]{1,512}$")
_SNAPSHOT_TOKEN = re.compile(r"^@SNAPSHOT_(FILE|DIR):([A-Za-z0-9._/-]+)$")
_SECRET_NAME = re.compile(
    r"(?:^|[_-])(?:SECRET|PASS(?:WORD|WD)?|TOKEN|PRIVATE|CREDENTIAL|AUTH|API[_-]?KEY|KEY|DSN|DATABASE_URL)(?:$|[_-])",
    re.IGNORECASE,
)
_CREDENTIAL_VALUE = re.compile(
    r"(?i)(?:bearer\s+[a-z0-9._~+/-]{1,}|basic\s+[a-z0-9+/=]{4,}|"
    r"(?:sk|gh[pousr]|xox[baprs])[-_][a-z0-9_-]{16,}|"
    r"eyj[a-z0-9_-]{10,}\.eyj[a-z0-9_-]{10,}|"
    r"(?:token|secret|password|passwd|api[_-]?key)=)"
)
_CREDENTIAL_BYTES = re.compile(
    rb"(?i)(?:bearer\s+[a-z0-9._~+/-]{1,}|basic\s+[a-z0-9+/=]{4,}|"
    rb"(?:sk|gh[pousr]|xox[baprs])[-_][a-z0-9_-]{16,}|"
    rb"eyj[a-z0-9_-]{10,}\.eyj[a-z0-9_-]{10,}|"
    rb"(?:token|secret|password|passwd|api[_-]?key)\s*[:=]\s*[^\s,;]+)"
)
_INTERPOLATION = re.compile(
    r"(?<!\$)\$(?:\{([A-Za-z_][A-Za-z0-9_]*)(?:(?::[-?+]|[-?+])[^}]*)?\}|([A-Za-z_][A-Za-z0-9_]*))"
)
_ESCAPED_INTERPOLATION = re.compile(r"\$\$(?:\{[^}]*\}|[A-Za-z_][A-Za-z0-9_]*)")
_UNPARSED_INTERPOLATION = re.compile(r"\$(?:\{|[A-Za-z_])")
_RESERVED_ENV_NAMES = {"SYSTEMROOT", "WINDIR"}
_MAX_SPEC_BYTES = 2 * 1024 * 1024
_MAX_INPUT_BYTES = 8 * 1024 * 1024
_MAX_RENDERED_BYTES = 16 * 1024 * 1024


class _ComposeSourceLoader(yaml.SafeLoader):
    """Safe YAML loader with the two Docker Compose merge tags we inspect."""


def _construct_compose_merge_tag(loader: _ComposeSourceLoader, node: yaml.Node) -> Any:
    if isinstance(node, yaml.ScalarNode):
        resolved_tag = loader.resolve(yaml.ScalarNode, node.value, (True, False))
        constructor = loader.yaml_constructors.get(resolved_tag)
        if constructor is None:
            raise yaml.constructor.ConstructorError(
                None, None, "Unsupported scalar resolution", node.start_mark
            )
        return constructor(loader, node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    raise yaml.constructor.ConstructorError(
        None, None, "Unsupported Compose merge-tag node", node.start_mark
    )


for _compose_merge_tag in ("!reset", "!override"):
    _ComposeSourceLoader.add_constructor(_compose_merge_tag, _construct_compose_merge_tag)


def _load_compose_documents(raw: bytes) -> list[Any]:
    return list(yaml.load_all(raw.decode("utf-8"), Loader=_ComposeSourceLoader))


def _sensitive_snapshot_path(path: str) -> bool:
    components = re.split(r"[^A-Za-z0-9]+", path.lower())
    sensitive_tokens = {
        "secret",
        "secrets",
        "password",
        "passwd",
        "token",
        "credential",
        "private",
        "auth",
        "key",
    }
    suffix = PurePosixPath(path).suffix.lower()
    return bool(sensitive_tokens.intersection(components)) or suffix in {
        ".pem",
        ".key",
        ".p8",
        ".p12",
        ".pfx",
    }


class ComposeRenderReplayError(ValueError):
    """Stable failure code without command output or environment values."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ReplayResult:
    """Safe receipt plus per-project canonical render bytes kept in memory."""

    receipt: dict[str, Any]
    rendered_compose: Mapping[str, bytes]


def _fail(code: str) -> None:
    raise ComposeRenderReplayError(code)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _safe_relative_path(value: Any) -> str:
    if not isinstance(value, str) or not value or "\\" in value:
        _fail("A22N_RENDER_INPUT_PATH_INVALID")
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or path.as_posix() != value
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        _fail("A22N_RENDER_INPUT_PATH_INVALID")
    return value


def _stable_read(root: Path, relative: str, expected_sha256: str) -> bytes:
    if not _HEX.fullmatch(expected_sha256):
        _fail("A22N_RENDER_INPUT_HASH_INVALID")
    path = root.joinpath(*PurePosixPath(relative).parts)
    try:
        if root.is_symlink() or not root.is_dir():
            _fail("A22N_RENDER_SNAPSHOT_ROOT_UNSAFE")
        resolved_root = root.resolve(strict=True)
        cursor = root
        for component in PurePosixPath(relative).parts:
            cursor = cursor / component
            if cursor.is_symlink():
                _fail("A22N_RENDER_INPUT_PATH_UNSAFE")
        resolved = path.resolve(strict=True)
        if resolved_root not in resolved.parents or path.is_symlink() or not resolved.is_file():
            _fail("A22N_RENDER_INPUT_PATH_UNSAFE")
        before = resolved.stat()
        with resolved.open("rb") as stream:
            raw = stream.read(_MAX_INPUT_BYTES + 1)
        after = resolved.stat()
    except ComposeRenderReplayError:
        raise
    except OSError as exc:
        raise ComposeRenderReplayError("A22N_RENDER_INPUT_UNAVAILABLE") from exc
    if len(raw) > _MAX_INPUT_BYTES:
        _fail("A22N_RENDER_INPUT_TOO_LARGE")
    identity_before = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
    identity_after = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
    if identity_before != identity_after or _sha(raw) != expected_sha256:
        _fail("A22N_RENDER_INPUT_HASH_MISMATCH")
    return raw


def _stable_binary_sha256(path: Path) -> str:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = None
    try:
        if path.is_symlink() or not path.is_file():
            _fail("A22N_RENDER_CLI_UNAVAILABLE")
        fd = os.open(path, flags)
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            _fail("A22N_RENDER_CLI_UNAVAILABLE")
        digest = hashlib.sha256()
        while chunk := os.read(fd, 1024 * 1024):
            digest.update(chunk)
        after = os.fstat(fd)
        if path.is_symlink():
            _fail("A22N_RENDER_CLI_CHANGED_DURING_HASH")
        named = path.stat()
        signature_before = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
        signature_after = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
        signature_named = (named.st_dev, named.st_ino, named.st_size, named.st_mtime_ns)
        if signature_before != signature_after or signature_after != signature_named:
            _fail("A22N_RENDER_CLI_CHANGED_DURING_HASH")
        return digest.hexdigest()
    except ComposeRenderReplayError:
        raise
    except OSError as exc:
        raise ComposeRenderReplayError("A22N_RENDER_CLI_UNAVAILABLE") from exc
    finally:
        if fd is not None:
            os.close(fd)


def _copy_pinned_binary(source: Path, destination: Path, expected_sha256: str) -> None:
    """Copy the exact verified standalone executable into the private snapshot."""
    source_flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    destination_flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
    )
    source_fd = destination_fd = None
    try:
        if source.is_symlink() or not source.is_file():
            _fail("A22N_RENDER_CLI_UNAVAILABLE")
        source_fd = os.open(source, source_flags)
        before = os.fstat(source_fd)
        if not stat.S_ISREG(before.st_mode):
            _fail("A22N_RENDER_CLI_UNAVAILABLE")
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        destination_fd = os.open(destination, destination_flags, 0o700)
        digest = hashlib.sha256()
        while chunk := os.read(source_fd, 1024 * 1024):
            digest.update(chunk)
            view = memoryview(chunk)
            while view:
                written = os.write(destination_fd, view)
                if written <= 0:
                    _fail("A22N_RENDER_CLI_COPY_FAILED")
                view = view[written:]
        os.fsync(destination_fd)
        after = os.fstat(source_fd)
        if source.is_symlink():
            _fail("A22N_RENDER_CLI_CHANGED_DURING_COPY")
        named = source.stat()
        signature_before = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
        signature_after = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
        signature_named = (named.st_dev, named.st_ino, named.st_size, named.st_mtime_ns)
        if signature_before != signature_after or signature_after != signature_named:
            _fail("A22N_RENDER_CLI_CHANGED_DURING_COPY")
        if digest.hexdigest() != expected_sha256:
            _fail("A22N_RENDER_CLI_HASH_MISMATCH")
        os.close(destination_fd)
        destination_fd = None
        if os.name != "nt":
            destination.chmod(0o700)
        if _stable_binary_sha256(destination) != expected_sha256:
            _fail("A22N_RENDER_CLI_COPY_HASH_MISMATCH")
    except ComposeRenderReplayError:
        raise
    except OSError as exc:
        raise ComposeRenderReplayError("A22N_RENDER_CLI_COPY_FAILED") from exc
    finally:
        if source_fd is not None:
            os.close(source_fd)
        if destination_fd is not None:
            os.close(destination_fd)


def _directory_inventory_sha256(
    directory: str,
    inventory: Mapping[str, str],
    directories: Sequence[str] = (),
) -> str:
    prefix = directory.rstrip("/") + "/"
    entries: list[dict[str, str]] = [
        {"kind": "file", "path": path[len(prefix) :], "sha256": digest}
        for path, digest in sorted(inventory.items())
        if path.startswith(prefix)
    ]
    entries.extend(
        {"kind": "directory", "path": path[len(prefix) :]}
        for path in sorted(directories)
        if path.startswith(prefix)
    )
    entries.sort(key=lambda entry: (entry["path"], entry["kind"]))
    return _sha(_canonical(entries))


def _validate_directory_snapshot(
    root: Path,
    directory: str,
    inventory: Mapping[str, str],
    directories: Mapping[str, str],
    expected_directory_sha256: str,
) -> None:
    """Require the real directory tree to exactly match its pinned regular files."""
    prefix = directory.rstrip("/") + "/"
    expected = {path: digest for path, digest in inventory.items() if path.startswith(prefix)}
    expected_directories = {path for path in directories if path.startswith(prefix)}
    if (
        _directory_inventory_sha256(directory, expected, expected_directories)
        != expected_directory_sha256
    ):
        _fail("A22N_RENDER_DIRECTORY_INVENTORY_INVALID")
    base = root.joinpath(*PurePosixPath(directory).parts)
    actual: dict[str, str] = {}
    actual_directories: set[str] = set()
    try:
        if base.is_symlink() or not base.is_dir():
            _fail("A22N_RENDER_EXTERNAL_DIRECTORY_UNPINNED")
        for current, dirnames, filenames in os.walk(base, followlinks=False):
            current_path = Path(current)
            if any((current_path / name).is_symlink() for name in dirnames):
                _fail("A22N_RENDER_DIRECTORY_TREE_UNSAFE")
            actual_directories.update(
                (current_path / name).relative_to(root).as_posix() for name in dirnames
            )
            for filename in filenames:
                path = current_path / filename
                if path.is_symlink() or not path.is_file():
                    _fail("A22N_RENDER_DIRECTORY_TREE_UNSAFE")
                relative = path.relative_to(root).as_posix()
                before = path.stat()
                content = path.read_bytes()
                after = path.stat()
                before_id = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                after_id = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
                if before_id != after_id or len(content) > _MAX_INPUT_BYTES:
                    _fail("A22N_RENDER_DIRECTORY_TREE_CHANGED")
                if _sensitive_snapshot_path(relative) or _CREDENTIAL_BYTES.search(content):
                    if re.fullmatch(rb"SYNTHETIC_[A-Za-z0-9._-]{1,120}\n?", content) is None:
                        _fail("A22N_RENDER_NON_SYNTHETIC_FILE_REJECTED")
                actual[relative] = _sha(content)
    except ComposeRenderReplayError:
        raise
    except OSError as exc:
        raise ComposeRenderReplayError("A22N_RENDER_DIRECTORY_TREE_UNAVAILABLE") from exc
    if actual != expected or actual_directories != expected_directories:
        _fail("A22N_RENDER_DIRECTORY_TREE_MISMATCH")


def _prevalidate_compose_file_inputs(
    root: Path,
    project: Mapping[str, Any],
    inventory: Mapping[str, str],
    allowed_env: set[str],
) -> None:
    """Reject non-synthetic file-backed config/secret inputs before temp copy or CLI use."""
    compose_files = project["compose_files"]
    project_directory = PurePosixPath(compose_files[0]).parent.as_posix()
    for compose_path in compose_files:
        raw = _stable_read(root, compose_path, inventory[compose_path])
        if PurePosixPath(compose_path).name == ".env":
            _fail("A22N_RENDER_IMPLICIT_ENV_FILE_FORBIDDEN")
        _validate_compose_source(raw, allowed_env)
        try:
            documents = _load_compose_documents(raw)
        except (UnicodeError, yaml.YAMLError) as exc:
            raise ComposeRenderReplayError("A22N_RENDER_COMPOSE_SOURCE_INVALID") from exc
        for document in documents:
            if not isinstance(document, dict):
                continue
            for kind in ("configs", "secrets"):
                entries = document.get(kind, {})
                if not isinstance(entries, dict):
                    _fail("A22N_RENDER_EXTERNAL_FILE_REFERENCE_INVALID")
                for resource in entries.values():
                    if not isinstance(resource, dict):
                        _fail("A22N_RENDER_EXTERNAL_FILE_REFERENCE_INVALID")
                    if "file" not in resource:
                        _fail("A22N_RENDER_EXTERNAL_FILE_UNPINNED")
                    value = resource["file"]
                    if not isinstance(value, str) or "$" in value:
                        _fail("A22N_RENDER_EXTERNAL_FILE_REFERENCE_INVALID")
                    relative = posixpath.normpath(posixpath.join(project_directory, value))
                    relative = _safe_relative_path(relative)
                    digest = inventory.get(relative)
                    if digest is None:
                        _fail("A22N_RENDER_EXTERNAL_FILE_UNPINNED")
                    path = root.joinpath(*PurePosixPath(relative).parts)
                    try:
                        if path.is_symlink() or not path.is_file():
                            _fail("A22N_RENDER_EXTERNAL_FILE_UNPINNED")
                        before = path.stat()
                        if before.st_size > 132:
                            _fail("A22N_RENDER_NON_SYNTHETIC_FILE_REJECTED")
                        content = path.read_bytes()
                        after = path.stat()
                    except ComposeRenderReplayError:
                        raise
                    except OSError as exc:
                        raise ComposeRenderReplayError(
                            "A22N_RENDER_EXTERNAL_FILE_UNPINNED"
                        ) from exc
                    before_id = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                    after_id = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
                    if before_id != after_id or _sha(content) != digest:
                        _fail("A22N_RENDER_INPUT_HASH_MISMATCH")
                    if re.fullmatch(rb"SYNTHETIC_[A-Za-z0-9._-]{1,120}\n?", content) is None:
                        _fail("A22N_RENDER_NON_SYNTHETIC_FILE_REJECTED")


def _validate_spec(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {
        "schema_version",
        "scope",
        "compose_cli",
        "control_network_name",
        "projects",
    }:
        _fail("A22N_RENDER_SPEC_INVALID")
    if (
        value["schema_version"] != "a22n-compose-render-spec-v1"
        or value["scope"] != "candidate_only_offline_replay"
    ):
        _fail("A22N_RENDER_SPEC_INVALID")
    if not isinstance(value["control_network_name"], str) or not re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}",
        value["control_network_name"],
    ):
        _fail("A22N_RENDER_CONTROL_NETWORK_NAME_INVALID")
    cli = value["compose_cli"]
    if not isinstance(cli, dict) or set(cli) != {"binary_path", "binary_sha256", "version"}:
        _fail("A22N_RENDER_CLI_PIN_INVALID")
    if (
        not isinstance(cli["binary_path"], str)
        or not Path(cli["binary_path"]).is_absolute()
        or not isinstance(cli["binary_sha256"], str)
        or not _HEX.fullmatch(cli["binary_sha256"])
        or not isinstance(cli["version"], str)
        or not _VERSION.fullmatch(cli["version"])
    ):
        _fail("A22N_RENDER_CLI_PIN_INVALID")
    projects = value["projects"]
    if not isinstance(projects, list) or len(projects) != 2:
        _fail("A22N_RENDER_TWO_PROJECTS_REQUIRED")
    keys, names = set(), set()
    for project in projects:
        if not isinstance(project, dict) or set(project) != {
            "key",
            "project_name",
            "compose_files",
            "snapshot_files",
            "snapshot_directories",
            "environment_allowlist",
            "environment_sha256",
            "rendered_compose_sha256",
            "control_network_services",
        }:
            _fail("A22N_RENDER_PROJECT_SPEC_INVALID")
        key, name = project["key"], project["project_name"]
        if (
            key not in {"owner", "news"}
            or not isinstance(name, str)
            or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", name)
            or key in keys
            or name in names
        ):
            _fail("A22N_RENDER_PROJECT_IDENTITY_INVALID")
        keys.add(key)
        names.add(name)
        compose_files, snapshot_files = project["compose_files"], project["snapshot_files"]
        if (
            not isinstance(compose_files, list)
            or not compose_files
            or not isinstance(snapshot_files, list)
            or not snapshot_files
        ):
            _fail("A22N_RENDER_SOURCE_INVENTORY_INVALID")
        inventory: dict[str, str] = {}
        for row in snapshot_files:
            if not isinstance(row, dict) or set(row) != {"path", "sha256"}:
                _fail("A22N_RENDER_SOURCE_INVENTORY_INVALID")
            path = _safe_relative_path(row["path"])
            if (
                path in inventory
                or PurePosixPath(path).name == ".env"
                or not isinstance(row["sha256"], str)
                or not _HEX.fullmatch(row["sha256"])
            ):
                _fail("A22N_RENDER_SOURCE_INVENTORY_INVALID")
            inventory[path] = row["sha256"]
        directories = project["snapshot_directories"]
        if not isinstance(directories, list):
            _fail("A22N_RENDER_DIRECTORY_INVENTORY_INVALID")
        directory_map: dict[str, str] = {}
        for row in directories:
            if not isinstance(row, dict) or set(row) != {"path", "sha256"}:
                _fail("A22N_RENDER_DIRECTORY_INVENTORY_INVALID")
            path = _safe_relative_path(row["path"])
            if (
                PurePosixPath(path).name == ".env"
                or path in directory_map
                or not isinstance(row["sha256"], str)
                or not _HEX.fullmatch(row["sha256"])
            ):
                _fail("A22N_RENDER_DIRECTORY_INVENTORY_INVALID")
            directory_map[path] = row["sha256"]
        for path, digest in directory_map.items():
            if digest != _directory_inventory_sha256(path, inventory, directory_map):
                _fail("A22N_RENDER_DIRECTORY_INVENTORY_INVALID")
        for compose_path in compose_files:
            path = _safe_relative_path(compose_path)
            if PurePosixPath(path).name == ".env":
                _fail("A22N_RENDER_IMPLICIT_ENV_FILE_FORBIDDEN")
            if path not in inventory:
                _fail("A22N_RENDER_COMPOSE_CLOSURE_INCOMPLETE")
        control_services = project["control_network_services"]
        if (
            not isinstance(control_services, list)
            or not control_services
            or any(
                not isinstance(item, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", item)
                for item in control_services
            )
            or control_services != sorted(set(control_services))
        ):
            _fail("A22N_RENDER_CONTROL_NETWORK_SERVICES_INVALID")
        allowlist = project["environment_allowlist"]
        if (
            not isinstance(allowlist, list)
            or any(not isinstance(item, str) or not _ENV_NAME.fullmatch(item) for item in allowlist)
            or any(item.upper() in _RESERVED_ENV_NAMES for item in allowlist)
            or len(set(allowlist)) != len(allowlist)
            or allowlist != sorted(allowlist)
        ):
            _fail("A22N_RENDER_ENV_ALLOWLIST_INVALID")
        if (
            not isinstance(project["environment_sha256"], str)
            or not _HEX.fullmatch(project["environment_sha256"])
            or not isinstance(project["rendered_compose_sha256"], str)
            or not _HEX.fullmatch(project["rendered_compose_sha256"])
        ):
            _fail("A22N_RENDER_PROJECT_HASH_INVALID")
    if keys != {"owner", "news"}:
        _fail("A22N_RENDER_TWO_PROJECTS_REQUIRED")
    return value


def _environment_bytes(allowlist: Sequence[str], environment: Mapping[str, str]) -> bytes:
    if set(environment) != set(allowlist):
        _fail("A22N_RENDER_ENV_ALLOWLIST_MISMATCH")
    rows = []
    for key in allowlist:
        value = environment.get(key)
        if (
            not isinstance(value, str)
            or not _ENV_VALUE.fullmatch(value)
            or ("=" in value or "\n" in value or "\r" in value)
        ):
            _fail("A22N_RENDER_ENV_VALUE_INVALID")
        if _CREDENTIAL_VALUE.search(value) and not value.startswith("SYNTHETIC_"):
            _fail("A22N_RENDER_CREDENTIAL_SHAPED_VALUE_REJECTED")
        path_token = _SNAPSHOT_TOKEN.fullmatch(value)
        if (
            _SECRET_NAME.search(key)
            and not value.startswith("SYNTHETIC_")
            and not (key.upper().endswith("_FILE") and path_token and path_token.group(1) == "FILE")
        ):
            _fail("A22N_RENDER_NON_SYNTHETIC_SECRET_REJECTED")
        if path_token:
            _safe_relative_path(path_token.group(2))
        elif value.startswith("@SNAPSHOT_"):
            _fail("A22N_RENDER_ENV_SNAPSHOT_TOKEN_INVALID")
        rows.append(f"{key}={value}\n")
    return "".join(rows).encode("ascii")


def _materialize_environment(
    values: Mapping[str, str],
    inventory: Mapping[str, str],
    directories: Mapping[str, str],
    temp_root: Path,
) -> bytes:
    rows = []
    for key in sorted(values):
        value = values[key]
        match = _SNAPSHOT_TOKEN.fullmatch(value)
        if match:
            kind, relative = match.groups()
            if kind == "FILE" and relative not in inventory:
                _fail("A22N_RENDER_EXTERNAL_FILE_UNPINNED")
            if kind == "DIR" and relative not in directories:
                _fail("A22N_RENDER_EXTERNAL_DIRECTORY_UNPINNED")
            if kind == "DIR":
                temp_root.joinpath(*PurePosixPath(relative).parts).mkdir(
                    mode=0o700, parents=True, exist_ok=True
                )
            value = str(temp_root.joinpath(*PurePosixPath(relative).parts))
        rows.append(f"{key}={value}\n")
    return "".join(rows).encode("ascii")


def _controlled_environment(temp_root: Path) -> dict[str, str]:
    result = {
        "HOME": str(temp_root),
        "DOCKER_CONFIG": str(temp_root / "docker-config"),
        "DOCKER_CONTEXT": "default",
        "PATH": "",
        "TMPDIR": str(temp_root),
        "TEMP": str(temp_root),
        "TMP": str(temp_root),
    }
    for key in ("SYSTEMROOT", "WINDIR"):
        value = os.environ.get(key)
        if value:
            result[key] = value
    # Explicitly exclude daemon routing and all inherited user environment.
    result.pop("DOCKER_HOST", None)
    return result


def _normalize_render(value: Any, temp_root: Path) -> bytes:
    roots = {str(temp_root), str(temp_root).replace("\\", "/")}

    def normalize(item: Any) -> Any:
        if isinstance(item, dict):
            return {key: normalize(child) for key, child in item.items()}
        if isinstance(item, list):
            return [normalize(child) for child in item]
        if isinstance(item, str):
            for root in sorted(roots, key=len, reverse=True):
                item = item.replace(root, "${A22N_SNAPSHOT_ROOT}")
            return item.replace("\\", "/") if item.startswith("${A22N_SNAPSHOT_ROOT}") else item
        return item

    return _canonical(normalize(value))


def _validate_compose_source(raw: bytes, allowlist: set[str]) -> None:
    try:
        documents = _load_compose_documents(raw)
    except (UnicodeError, yaml.YAMLError) as exc:
        raise ComposeRenderReplayError("A22N_RENDER_COMPOSE_SOURCE_INVALID") from exc
    referenced: set[str] = set()

    def interpolation_names(value: str) -> set[str]:
        unescaped = _ESCAPED_INTERPOLATION.sub("", value)
        matches = list(_INTERPOLATION.finditer(unescaped))
        for match in matches:
            if "$" in match.group(0)[1:]:
                _fail("A22N_RENDER_NESTED_INTERPOLATION_UNSUPPORTED")
        remainder = _INTERPOLATION.sub("", unescaped)
        if _UNPARSED_INTERPOLATION.search(remainder):
            _fail("A22N_RENDER_INTERPOLATION_SYNTAX_UNSUPPORTED")
        return {match.group(1) or match.group(2) for match in matches}

    def visit(value: Any, key: Any = None) -> None:
        if isinstance(value, dict):
            if "env_file" in value:
                _fail("A22N_RENDER_ENV_FILE_REFERENCE_FORBIDDEN")
            if "include" in value:
                _fail("A22N_RENDER_INCLUDE_REFERENCE_UNSUPPORTED")
            if "extends" in value:
                _fail("A22N_RENDER_EXTENDS_REFERENCE_UNSUPPORTED")
            if "build" in value:
                _fail("A22N_RENDER_BUILD_CONTEXT_UNSUPPORTED")
            for child_key, child in value.items():
                if (
                    isinstance(child_key, str)
                    and _SECRET_NAME.search(child_key)
                    and not isinstance(child, str)
                ):
                    file_backed_reference = (
                        isinstance(child, dict)
                        and set(child) == {"file"}
                        and isinstance(child.get("file"), str)
                    )
                    if not file_backed_reference and child is not None:
                        _fail("A22N_RENDER_LITERAL_SENSITIVE_VALUE_REJECTED")
                visit(child, child_key)
        elif isinstance(value, list):
            for child in value:
                visit(child)
        elif isinstance(value, str):
            names = interpolation_names(value)
            if names & _RESERVED_ENV_NAMES:
                _fail("A22N_RENDER_RESERVED_ENV_REFERENCE")
            if not names and _CREDENTIAL_VALUE.search(value) and not value.startswith("SYNTHETIC_"):
                _fail("A22N_RENDER_LITERAL_CREDENTIAL_REJECTED")
            if isinstance(key, str) and _SECRET_NAME.search(key):
                synthetic = value.startswith("SYNTHETIC_")
                pinned_interpolation = bool(names) and names.issubset(allowlist)
                snapshot_file = (
                    key.upper().endswith("_FILE")
                    and _SNAPSHOT_TOKEN.fullmatch(value) is not None
                    and _SNAPSHOT_TOKEN.fullmatch(value).group(1) == "FILE"
                )
                runtime_secret_file = (
                    key.upper().endswith("_FILE")
                    and value.startswith("/run/secrets/")
                    and ".." not in PurePosixPath(value).parts
                )
                if not (
                    synthetic
                    or pinned_interpolation
                    or snapshot_file
                    or runtime_secret_file
                    or names
                ):
                    _fail("A22N_RENDER_LITERAL_SENSITIVE_VALUE_REJECTED")
            referenced.update(names)

    for document in documents:
        if document is not None:
            if not isinstance(document, dict):
                _fail("A22N_RENDER_COMPOSE_SOURCE_INVALID")
            visit(document)
    if not referenced.issubset(allowlist):
        _fail("A22N_RENDER_ENV_REFERENCE_OUTSIDE_ALLOWLIST")


def _relative_snapshot_path(value: Any, temp_root: Path) -> tuple[str, Path]:
    if not isinstance(value, str):
        _fail("A22N_RENDER_EXTERNAL_FILE_REFERENCE_INVALID")
    path = Path(value)
    try:
        resolved_root = temp_root.resolve(strict=True)
        resolved = path.resolve(strict=True)
        if resolved_root not in resolved.parents and resolved != resolved_root:
            _fail("A22N_RENDER_EXTERNAL_FILE_UNPINNED")
        relative = PurePosixPath(resolved.relative_to(resolved_root).as_posix()).as_posix()
    except (OSError, ValueError) as exc:
        raise ComposeRenderReplayError("A22N_RENDER_EXTERNAL_FILE_UNPINNED") from exc
    return relative, resolved


def _require_captured_file(value: Any, *, inventory: Mapping[str, str], temp_root: Path) -> None:
    relative, resolved = _relative_snapshot_path(value, temp_root)
    try:
        is_regular = stat.S_ISREG(resolved.stat().st_mode)
    except OSError as exc:
        raise ComposeRenderReplayError("A22N_RENDER_EXTERNAL_FILE_UNPINNED") from exc
    if relative not in inventory or not is_regular:
        _fail("A22N_RENDER_EXTERNAL_FILE_UNPINNED")


def _require_captured_directory(
    value: Any,
    *,
    directories: Mapping[str, str],
    temp_root: Path,
) -> None:
    relative, resolved = _relative_snapshot_path(value, temp_root)
    if relative not in directories or not resolved.is_dir():
        _fail("A22N_RENDER_EXTERNAL_DIRECTORY_UNPINNED")


def _validate_render_file_closure(
    value: dict[str, Any],
    *,
    inventory: Mapping[str, str],
    directories: Mapping[str, str],
    captured: Mapping[str, bytes],
    temp_root: Path,
) -> None:
    for kind in ("configs", "secrets"):
        entries = value.get(kind, {})
        if not isinstance(entries, dict):
            _fail("A22N_RENDER_EXTERNAL_FILE_REFERENCE_INVALID")
        for config in entries.values():
            if not isinstance(config, dict):
                _fail("A22N_RENDER_EXTERNAL_FILE_REFERENCE_INVALID")
            if "file" not in config:
                _fail("A22N_RENDER_EXTERNAL_FILE_UNPINNED")
            relative, _ = _relative_snapshot_path(config["file"], temp_root)
            _require_captured_file(config["file"], inventory=inventory, temp_root=temp_root)
            content = captured.get(relative)
            if (
                content is None
                or re.fullmatch(rb"SYNTHETIC_[A-Za-z0-9._-]{1,120}\n?", content) is None
            ):
                _fail("A22N_RENDER_NON_SYNTHETIC_FILE_REJECTED")
    for service in value.get("services", {}).values():
        if not isinstance(service, dict):
            _fail("A22N_RENDER_EXTERNAL_FILE_REFERENCE_INVALID")
        if service.get("build") is not None:
            _fail("A22N_RENDER_BUILD_CONTEXT_UNSUPPORTED")
        volumes = service.get("volumes", [])
        if not isinstance(volumes, list):
            _fail("A22N_RENDER_EXTERNAL_FILE_REFERENCE_INVALID")
        for volume in volumes:
            if isinstance(volume, dict) and volume.get("type") == "bind":
                source = volume.get("source")
                try:
                    relative, resolved = _relative_snapshot_path(source, temp_root)
                except ComposeRenderReplayError:
                    _fail("A22N_RENDER_EXTERNAL_FILE_UNPINNED")
                if stat.S_ISREG(resolved.stat().st_mode):
                    if relative not in inventory:
                        _fail("A22N_RENDER_EXTERNAL_FILE_UNPINNED")
                elif resolved.is_dir():
                    _require_captured_directory(
                        source, directories=directories, temp_root=temp_root
                    )
                else:
                    _fail("A22N_RENDER_EXTERNAL_FILE_UNPINNED")


def _validate_control_network(
    value: dict[str, Any],
    *,
    project_key: str,
    network_name: str,
    expected_services: Sequence[str],
) -> None:
    networks = value.get("networks")
    services = value.get("services")
    if not isinstance(networks, dict) or not isinstance(services, dict):
        _fail("A22N_RENDER_CONTROL_NETWORK_INVENTORY_INVALID")
    control = networks.get("control")
    if not isinstance(control, dict) or control.get("name") != network_name:
        _fail("A22N_RENDER_CONTROL_NETWORK_NAME_MISMATCH")
    external = control.get("external", False)
    if project_key == "owner":
        if external is not False or control.get("internal") is not True:
            _fail("A22N_RENDER_OWNER_CONTROL_NETWORK_POLICY_MISMATCH")
    elif external is not True or "internal" in control:
        _fail("A22N_RENDER_NEWS_CONTROL_NETWORK_POLICY_MISMATCH")
    attached = []
    for service_name, config in services.items():
        if not isinstance(config, dict):
            _fail("A22N_RENDER_CONTROL_NETWORK_INVENTORY_INVALID")
        attached_networks = config.get("networks", {})
        if isinstance(attached_networks, list):
            names = attached_networks
        elif isinstance(attached_networks, dict):
            names = list(attached_networks)
        else:
            _fail("A22N_RENDER_CONTROL_NETWORK_INVENTORY_INVALID")
        if "control" in names:
            attached.append(service_name)
    if sorted(attached) != list(expected_services):
        _fail("A22N_RENDER_CONTROL_NETWORK_SERVICE_SET_MISMATCH")


def _run(
    command: Sequence[str],
    *,
    cwd: Path,
    environment: Mapping[str, str],
    timeout: int,
    runner: Callable[..., Any],
) -> bytes:
    try:
        result = runner(
            list(command),
            cwd=str(cwd),
            env=dict(environment),
            capture_output=True,
            text=False,
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as exc:
        raise ComposeRenderReplayError("A22N_RENDER_COMMAND_TIMEOUT") from exc
    except OSError as exc:
        raise ComposeRenderReplayError("A22N_RENDER_COMMAND_UNAVAILABLE") from exc
    if result.returncode != 0:
        # stderr can echo interpolation values; return only a stable code.
        _fail("A22N_RENDER_COMMAND_FAILED")
    raw = result.stdout
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    if not isinstance(raw, bytes) or len(raw) > _MAX_RENDERED_BYTES:
        _fail("A22N_RENDER_COMMAND_OUTPUT_INVALID")
    return raw


def replay_compose_projects(
    *,
    root: Path,
    spec_bytes: bytes,
    expected_spec_sha256: str,
    environment_by_project: Mapping[str, Mapping[str, str]],
    runner: Callable[..., Any] = subprocess.run,
) -> ReplayResult:
    """Render exact owner and NEWS snapshots and compare against pinned bytes.

    Only ``version --short`` and ``config --format json`` are invoked. The
    Compose config command is offline and this function deliberately does not
    expose Docker creation/startup operations.
    """
    if (
        not isinstance(spec_bytes, bytes)
        or len(spec_bytes) > _MAX_SPEC_BYTES
        or not isinstance(expected_spec_sha256, str)
        or not _HEX.fullmatch(expected_spec_sha256)
        or _sha(spec_bytes) != expected_spec_sha256
    ):
        _fail("A22N_RENDER_SPEC_PIN_MISMATCH")
    try:
        raw_spec = strict_json_loads(spec_bytes)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise ComposeRenderReplayError("A22N_RENDER_SPEC_INVALID") from exc
    spec = _validate_spec(raw_spec)
    if not isinstance(environment_by_project, Mapping) or set(environment_by_project) != {
        "owner",
        "news",
    }:
        _fail("A22N_RENDER_ENV_PROJECTS_INVALID")

    prepared: dict[str, dict[str, Any]] = {}
    for project in sorted(spec["projects"], key=lambda row: row["key"]):
        key = project["key"]
        env_values = environment_by_project[key]
        env_contract_bytes = _environment_bytes(project["environment_allowlist"], env_values)
        if (
            _sha(_canonical({"values": env_contract_bytes.decode("ascii")}))
            != project["environment_sha256"]
        ):
            _fail("A22N_RENDER_ENV_HASH_MISMATCH")
        inventory = {row["path"]: row["sha256"] for row in project["snapshot_files"]}
        directories = {row["path"]: row["sha256"] for row in project["snapshot_directories"]}
        _prevalidate_compose_file_inputs(
            root, project, inventory, set(project["environment_allowlist"])
        )
        for directory, digest in directories.items():
            _validate_directory_snapshot(root, directory, inventory, directories, digest)
        captured = {}
        for path in sorted(inventory):
            content = _stable_read(root, path, inventory[path])
            if PurePosixPath(path).name == ".env":
                _fail("A22N_RENDER_IMPLICIT_ENV_FILE_FORBIDDEN")
            captured[path] = content
        prepared[key] = {
            "environment": env_values,
            "inventory": inventory,
            "directories": directories,
            "captured": captured,
        }

    source_binary = Path(spec["compose_cli"]["binary_path"])

    rendered: dict[str, bytes] = {}
    project_receipts = []
    with tempfile.TemporaryDirectory(prefix="a22n-compose-replay-") as temp_name:
        temp_root = Path(temp_name).resolve()
        (temp_root / "docker-config").mkdir(mode=0o700)
        controlled_env = _controlled_environment(temp_root)
        private_binary = temp_root / "bin" / source_binary.name
        _copy_pinned_binary(source_binary, private_binary, spec["compose_cli"]["binary_sha256"])
        prefix = [str(private_binary)]
        version_output = (
            _run(
                [*prefix, "version", "--short"],
                cwd=temp_root,
                environment=controlled_env,
                timeout=30,
                runner=runner,
            )
            .decode("utf-8", errors="strict")
            .strip()
        )
        match = _VERSION.fullmatch(version_output)
        pinned_version = _VERSION.fullmatch(spec["compose_cli"]["version"])
        if match is None or pinned_version is None or match.group(1) != pinned_version.group(1):
            _fail("A22N_RENDER_CLI_VERSION_MISMATCH")
        if _stable_binary_sha256(private_binary) != spec["compose_cli"]["binary_sha256"]:
            _fail("A22N_RENDER_CLI_COPY_HASH_MISMATCH")

        for project in sorted(spec["projects"], key=lambda row: row["key"]):
            key = project["key"]
            project_inputs = prepared[key]
            env_values = project_inputs["environment"]
            inventory = project_inputs["inventory"]
            directories = project_inputs["directories"]
            captured = project_inputs["captured"]
            for path, content in captured.items():
                target = temp_root.joinpath(*PurePosixPath(path).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
            for directory in directories:
                temp_root.joinpath(*PurePosixPath(directory).parts).mkdir(
                    mode=0o700, parents=True, exist_ok=True
                )
            for compose_path in project["compose_files"]:
                _validate_compose_source(
                    captured[compose_path], set(project["environment_allowlist"])
                )
            env_bytes = _materialize_environment(env_values, inventory, directories, temp_root)
            env_file = temp_root / f".{key}.synthetic.env"
            env_file.write_bytes(env_bytes)
            try:
                env_file.chmod(0o600)
            except OSError:
                # The values have already been constrained to synthetic data.
                pass
            compose_paths = [
                temp_root.joinpath(*PurePosixPath(path).parts) for path in project["compose_files"]
            ]
            project_directory = compose_paths[0].parent
            command = [
                *prefix,
                "--env-file",
                str(env_file),
                "--project-name",
                project["project_name"],
                "--project-directory",
                str(project_directory),
            ]
            for compose_path in compose_paths:
                command.extend(("--file", str(compose_path)))
            command.extend(("config", "--format", "json"))
            output = _run(
                command, cwd=temp_root, environment=controlled_env, timeout=60, runner=runner
            )
            try:
                rendered_value = strict_json_loads(output)
            except (ValueError, UnicodeError, RecursionError) as exc:
                raise ComposeRenderReplayError("A22N_RENDER_CONFIG_JSON_INVALID") from exc
            if (
                not isinstance(rendered_value, dict)
                or rendered_value.get("name") != project["project_name"]
            ):
                _fail("A22N_RENDER_PROJECT_NAME_MISMATCH")
            _validate_control_network(
                rendered_value,
                project_key=key,
                network_name=spec["control_network_name"],
                expected_services=project["control_network_services"],
            )
            _validate_render_file_closure(
                rendered_value,
                inventory=inventory,
                directories=directories,
                captured=captured,
                temp_root=temp_root,
            )
            canonical_rendered = _normalize_render(rendered_value, temp_root)
            digest = _sha(canonical_rendered)
            if digest != project["rendered_compose_sha256"]:
                _fail("A22N_RENDER_PINNED_COMPOSE_MISMATCH")
            rendered[key] = canonical_rendered
            project_receipts.append(
                {
                    "key": key,
                    "project_name": project["project_name"],
                    "compose_files_in_order": list(project["compose_files"]),
                    "snapshot_files": [
                        {"path": path, "sha256": inventory[path]} for path in sorted(inventory)
                    ],
                    "snapshot_directories": [
                        {"path": path, "sha256": directories[path]} for path in sorted(directories)
                    ],
                    "environment_allowlist": list(project["environment_allowlist"]),
                    "environment_values_sha256": project["environment_sha256"],
                    "rendered_compose_sha256": digest,
                }
            )
            # Recheck source files against captured bytes after renderer use.
            for path, content in captured.items():
                if _sha(_stable_read(root, path, inventory[path])) != _sha(content):
                    _fail("A22N_RENDER_INPUT_CHANGED_DURING_REPLAY")
            for directory, digest in directories.items():
                _validate_directory_snapshot(root, directory, inventory, directories, digest)
            if _stable_binary_sha256(private_binary) != spec["compose_cli"]["binary_sha256"]:
                _fail("A22N_RENDER_CLI_COPY_CHANGED_DURING_REPLAY")

        for project in prepared.values():
            inventory = project["inventory"]
            for path, content in project["captured"].items():
                if _sha(_stable_read(root, path, inventory[path])) != _sha(content):
                    _fail("A22N_RENDER_INPUT_CHANGED_DURING_REPLAY")
            for directory, digest in project["directories"].items():
                _validate_directory_snapshot(
                    root, directory, inventory, project["directories"], digest
                )

    receipt_value = {
        "schema_version": "a22n-compose-render-receipt-v1",
        "scope": "candidate_only_offline_replay",
        "spec_sha256": expected_spec_sha256,
        "compose_cli_version": _VERSION.fullmatch(spec["compose_cli"]["version"]).group(1),
        "compose_cli_binary_sha256": spec["compose_cli"]["binary_sha256"],
        "projects": project_receipts,
        "daemon_contacted": False,
        "executable": False,
    }
    return ReplayResult(receipt=receipt_value, rendered_compose=rendered)
