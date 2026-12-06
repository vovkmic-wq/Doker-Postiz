"""NEWS-only authenticated OpenCode wrapper bound to one private RPC address."""

from __future__ import annotations

import ipaddress
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
import uuid


ACCESS_URL = "http://news-prepare-opencode:4108"
PORT = 4108
CONFIG_RELATIVE_PATH = Path("data/opencode-runtime/opencode.json")
PROJECT_CONFIG_NAME = "opencode.json"
SESSION_ROOT = Path("/srv/editorial/data/opencode-session")


def _bind_address(value: str, subnet_value: str) -> str:
    try:
        address = ipaddress.ip_address(value)
        subnet = ipaddress.ip_network(subnet_value, strict=True)
    except ValueError:
        raise ValueError("NEWS_OPENCODE_RPC_BIND_INVALID") from None
    if (address.version != 4 or not address.is_private or address.is_loopback
            or address.is_link_local or address.is_multicast or address.is_unspecified
            or address.is_reserved or subnet.version != 4 or address not in subnet
            or address in {subnet.network_address, subnet.broadcast_address,
                           subnet.network_address + 1}):
        raise ValueError("NEWS_OPENCODE_RPC_BIND_INVALID")
    return str(address)


def _write_access(access_root: Path, password: str) -> None:
    if not password or any(ch in password for ch in "\r\n"):
        raise ValueError("NEWS_OPENCODE_RPC_CREDENTIAL_INVALID")
    if (access_root.is_symlink() or not access_root.is_dir()
            or access_root.absolute() != access_root.resolve(strict=True)):
        raise ValueError("NEWS_OPENCODE_RPC_RUNTIME_INVALID")
    directory = access_root.resolve(strict=True)
    try:
        metadata = directory.stat()
        getuid = getattr(os, "getuid", None)
        if not callable(getuid):
            raise ValueError("NEWS_OPENCODE_RPC_OWNER_CHECK_UNAVAILABLE")
        if metadata.st_uid != getuid():
            raise ValueError("NEWS_OPENCODE_RPC_RUNTIME_INVALID")
        directory.chmod(0o700)
    except OSError:
        raise ValueError("NEWS_OPENCODE_RPC_RUNTIME_INVALID") from None
    access = directory / "access.json"
    temporary = directory / f".access.{uuid.uuid4().hex}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(temporary, flags, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(json.dumps(
                {"base_url": ACCESS_URL, "password": password},
                sort_keys=True, separators=(",", ":"),
            ).encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, access)
        if os.name != "nt":
            access.chmod(0o600)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise ValueError("NEWS_OPENCODE_RPC_ACCESS_WRITE_FAILED") from None


def server_argv(binary: str, bind_address: str, subnet: str) -> list[str]:
    """Build the only supported command: exact private address and fixed port."""
    address = _bind_address(bind_address, subnet)
    return [binary, "serve", "--hostname", address, "--port", str(PORT)]


def _file_identity(info: os.stat_result) -> tuple[int, ...]:
    if os.name == "nt":
        # Windows may report creation/change timestamps differently through
        # pathname and descriptor stat calls even for the same open file.
        return (info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_gid,
                info.st_size, info.st_mtime_ns)
    return (info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_gid,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _read_config_source(runtime_root: Path, uid: int, *, test_only_allow_no_nofollow: bool) -> bytes:
    current = runtime_root
    for component in ("data", "opencode-runtime"):
        current = current / component
        try:
            info = current.lstat()
        except OSError:
            raise ValueError("NEWS_OPENCODE_CONFIG_SOURCE_INVALID") from None
        if (stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode)
                or info.st_uid != uid
                or (os.name != "nt" and stat.S_IMODE(info.st_mode) != 0o700)):
            raise ValueError("NEWS_OPENCODE_CONFIG_SOURCE_INVALID")
    source = current / "opencode.json"
    nofollow = getattr(os, "O_NOFOLLOW", None)
    if nofollow is None and not test_only_allow_no_nofollow:
        raise ValueError("NEWS_OPENCODE_SECURE_OPEN_UNAVAILABLE")
    try:
        before_path = source.lstat()
        if stat.S_ISLNK(before_path.st_mode) or not stat.S_ISREG(before_path.st_mode):
            raise ValueError("NEWS_OPENCODE_CONFIG_SOURCE_INVALID")
        flags = os.O_RDONLY | (nofollow or 0)
        descriptor = os.open(source, flags)
        with os.fdopen(descriptor, "rb") as stream:
            before_fd = os.fstat(stream.fileno())
            if (not stat.S_ISREG(before_fd.st_mode) or before_fd.st_uid != uid
                    or (os.name != "nt" and stat.S_IMODE(before_fd.st_mode) != 0o600)
                    or _file_identity(before_fd) != _file_identity(before_path)):
                raise ValueError("NEWS_OPENCODE_CONFIG_SOURCE_INVALID")
            content = stream.read(1024 * 1024 + 1)
            after_fd = os.fstat(stream.fileno())
        after_path = source.lstat()
        if (len(content) > 1024 * 1024
                or _file_identity(before_fd) != _file_identity(after_fd)
                or _file_identity(after_fd) != _file_identity(after_path)):
            raise ValueError("NEWS_OPENCODE_CONFIG_SOURCE_INVALID")
    except OSError:
        raise ValueError("NEWS_OPENCODE_CONFIG_SOURCE_INVALID") from None
    try:
        document = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("NEWS_OPENCODE_CONFIG_SOURCE_INVALID") from None
    if (not isinstance(document, dict)
            or document.get("permissions") != [{"action": "*", "resource": "*", "effect": "deny"}]):
        raise ValueError("NEWS_OPENCODE_CONFIG_POLICY_INVALID")
    return content


def _publish_project_config(runtime_root: Path, content: bytes, uid: int) -> Path:
    target = runtime_root / PROJECT_CONFIG_NAME
    try:
        directory = runtime_root.stat()
        if (runtime_root.absolute() != runtime_root.resolve(strict=True)
                or not stat.S_ISDIR(directory.st_mode) or directory.st_uid != uid
                or (os.name != "nt" and stat.S_IMODE(directory.st_mode) != 0o700)):
            raise ValueError("NEWS_OPENCODE_PROJECT_CONFIG_UNTRUSTED")
        if target.is_symlink():
            raise ValueError("NEWS_OPENCODE_PROJECT_CONFIG_UNTRUSTED")
        if target.exists():
            current = target.lstat()
            if (not stat.S_ISREG(current.st_mode) or current.st_uid != uid
                    or (os.name != "nt" and stat.S_IMODE(current.st_mode) != 0o600)):
                raise ValueError("NEWS_OPENCODE_PROJECT_CONFIG_UNTRUSTED")
            if target.read_bytes() == content:
                return target
        descriptor, temporary_name = tempfile.mkstemp(prefix=".opencode.", suffix=".tmp",
                                                      dir=runtime_root)
        temporary = Path(temporary_name)
        with os.fdopen(descriptor, "wb") as stream:
            if os.name != "nt":
                os.fchmod(stream.fileno(), 0o600)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        final = target.lstat()
        if (stat.S_ISLNK(final.st_mode) or not stat.S_ISREG(final.st_mode)
                or final.st_uid != uid
                or (os.name != "nt" and stat.S_IMODE(final.st_mode) != 0o600)
                or target.read_bytes() != content):
            raise ValueError("NEWS_OPENCODE_PROJECT_CONFIG_UNTRUSTED")
        return target
    except OSError:
        raise ValueError("NEWS_OPENCODE_PROJECT_CONFIG_WRITE_FAILED") from None
    finally:
        if "temporary" in locals():
            temporary.unlink(missing_ok=True)


def run(runtime: Path, binary: str, bind_address: str, subnet: str, access_root: Path,
        *, session_root: Path | None = None, popen=subprocess.Popen,
        test_only_allow_no_nofollow: bool = False) -> int:
    """Supervise OpenCode, capturing only its generated password line."""
    command = server_argv(binary, bind_address, subnet)
    runtime_path = Path(runtime)
    if runtime_path.is_symlink() or runtime_path.absolute() != runtime_path.resolve(strict=True):
        raise ValueError("NEWS_OPENCODE_RPC_RUNTIME_INVALID")
    directory = runtime_path.resolve(strict=True)
    getuid = getattr(os, "getuid", None)
    if not callable(getuid):
        raise ValueError("NEWS_OPENCODE_OWNER_CHECK_UNAVAILABLE")
    uid = getuid()
    root_info = directory.stat()
    if (root_info.st_uid != uid
            or (os.name != "nt" and stat.S_IMODE(root_info.st_mode) != 0o700)):
        raise ValueError("NEWS_OPENCODE_RUNTIME_OWNERSHIP_INVALID")
    config_content = _read_config_source(directory, uid,
                                         test_only_allow_no_nofollow=test_only_allow_no_nofollow)
    project_root = directory if session_root is None else session_root
    _publish_project_config(project_root, config_content, uid)
    child_env = {key: value for key, value in os.environ.items()
                 if key.lower() not in {"http_proxy", "https_proxy", "all_proxy"}
                 and not key.upper().startswith("OPENCODE_CONFIG")}
    child = popen(
        command, cwd=project_root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
        env=child_env,
    )

    def stop(*_args):
        child.terminate()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        if child.stdout is None:
            raise RuntimeError("NEWS_OPENCODE_RPC_STDOUT_UNAVAILABLE")
        for line in child.stdout:
            if line.startswith("server password "):
                password = line.rstrip("\r\n").split(" ", 2)[2]
                _write_access(access_root, password)
                print("NEWS OpenCode authenticated endpoint ready.", flush=True)
        return child.wait()
    finally:
        child.terminate()


def main() -> int:
    try:
        root = Path(os.environ.get("NEWS_OPENCODE_RUNTIME_ROOT", "/runtime"))
        binary = "/usr/local/bin/opencode"
        address = os.environ.get("NEWS_OPENCODE_RPC_BIND_IP", "")
        subnet = os.environ.get("NEWS_OPENCODE_RPC_SUBNET", "")
        access_root = Path(os.environ.get("NEWS_OPENCODE_ACCESS_ROOT", "/access"))
        return run(root, binary, address, subnet, access_root, session_root=SESSION_ROOT)
    except (OSError, RuntimeError, ValueError):
        print("NEWS_OPENCODE_RPC_STARTUP_REJECTED", file=sys.stderr)
        return 78


if __name__ == "__main__":
    raise SystemExit(main())
