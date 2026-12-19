"""Сборка переносимого архива платформы и точного закреплённого исходника 0.15.28.

Архив содержит данные, а не исполняемый процесс; проверки закрепляют commit,
версию, пути, размеры и SHA-256 каждого файла до безопасного извлечения.
"""

from __future__ import annotations

import argparse
import ast
import ctypes
import errno
import hashlib
import io
import json
import lzma
import os
import re
import stat
import subprocess
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any


PACKAGE_VERSION = "0.15.28"
PINNED_SOURCE_SHA256 = "7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab"
PINNED_SOURCE_RELATIVE = Path("data/platform-e0/source-snapshot.zip")
NESTED_SOURCE_PREFIX = "data/platform-e0/build-source-20261125/"
PLATFORM_PREFIX = "multifunctional-platform/"
# Only these native Postiz changes replace files at the top of the pinned source tree.
# Its untouched baseline remains available under NESTED_SOURCE_PREFIX.
POSTIZ_OVERLAY = frozenset("deployment/postiz-max/" + name for name in (
    "Dockerfile.production", "build-production-image.cjs", "compose.profiles-ui.yaml",
    "editorial-manifest.json", "editorial.controller.ts", "patch-editorial.cjs",
    "profiles-panel.tsx", "profiles.page.tsx", "test-editorial-contract.cjs",
    "test-production-build.cjs",
))
BUNDLE_FORMAT = "multifunctional-platform-source-bundle-v2"
LEGACY_BUNDLE_FORMAT = "multifunctional-platform-source-bundle-v1"
INTERNAL_MANIFEST = "SOURCE-BUNDLE-MANIFEST.json"
MAX_FILES = 20_000
MAX_TOTAL_BYTES = 250 * 1024 * 1024
MAX_ARCHIVE_BYTES = 128 * 1024 * 1024
MAX_TAR_BYTES = 512 * 1024 * 1024
MAX_SIDECAR_BYTES = 8 * 1024 * 1024

_DENIED_PARTS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    ".ruff_cache", "secrets", "secret", "credentials", "credential", "cookies",
    "cookie", "docker-volumes", "volumes", "runtime-reports", "private-reports",
    "reports",
}
_DENIED_NAMES = {"sekrets.md", "id_rsa", "id_ed25519", "token.json", "cookies.txt"}
_DENIED_SUFFIXES = {".exe", ".msi", ".apk", ".deb", ".rpm", ".gguf", ".sqlite3", ".db"}
_SECRET_MARKERS = (
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    re.compile(rb"\bsk-[A-Za-z0-9_-]{40,}\b"),
    re.compile(rb"\b[0-9]{8,10}:[A-Za-z0-9_-]{35}\b"),
)
_HEX_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class BundleError(ValueError):
    """Безопасный код отказа сборки или проверки без вывода содержимого файлов."""


def _canonical(value: Any) -> bytes:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                          allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        raise BundleError("BUNDLE_MANIFEST_INVALID") from None


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_regular_bounded(path: Path, limit: int, *, too_large_code: str) -> bytes:
    """Read a stable regular file without following links or allocating past its bound."""
    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode):
            raise BundleError("BUNDLE_INPUT_NOT_REGULAR")
        if before.st_size > limit:
            raise BundleError(too_large_code)
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        try:
            opened = os.fstat(descriptor)
            if (not stat.S_ISREG(opened.st_mode)
                    or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino)):
                raise BundleError("BUNDLE_INPUT_CHANGED")
            if opened.st_size > limit:
                raise BundleError(too_large_code)
            chunks: list[bytes] = []
            total = 0
            while total <= limit:
                chunk = os.read(descriptor, min(1024 * 1024, limit + 1 - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
            after = os.fstat(descriptor)
            if total > limit:
                raise BundleError(too_large_code)
            if ((after.st_dev, after.st_ino) != (opened.st_dev, opened.st_ino)
                    or after.st_size != opened.st_size or total != after.st_size):
                raise BundleError("BUNDLE_INPUT_CHANGED")
            return b"".join(chunks)
        finally:
            os.close(descriptor)
    except BundleError:
        raise
    except OSError:
        raise BundleError("BUNDLE_INPUT_UNREADABLE") from None


def _json_without_duplicate_keys(data: bytes) -> Any:
    """Parse UTF-8 JSON while refusing duplicate keys at every object depth."""
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_object,
                      parse_constant=lambda _value: (_ for _ in ()).throw(ValueError("invalid constant")))


def _safe_path(name: str) -> PurePosixPath:
    """Проверить POSIX-путь и отказать для выхода наружу и приватных файлов."""
    path = PurePosixPath(name)
    if (not name or "\\" in name or path.is_absolute() or any(part in {"", ".", ".."}
            for part in path.parts) or path.as_posix() != name):
        raise BundleError("BUNDLE_PATH_INVALID")
    lowered = {part.lower() for part in path.parts}
    filename = path.name.lower()
    if (lowered & _DENIED_PARTS or filename in _DENIED_NAMES
            or filename.startswith(("secret.", "secrets.", "credential.",
                                    "credentials.", "cookie.", "cookies."))
            or filename.endswith(".log")
            or filename.endswith(tuple(_DENIED_SUFFIXES))
            or (filename.startswith(".env") and filename != ".env.example")):
        raise BundleError("BUNDLE_FORBIDDEN_PATH")
    return path


def _scan_bytes(data: bytes) -> None:
    if any(pattern.search(data) for pattern in _SECRET_MARKERS):
        raise BundleError("BUNDLE_SECRET_MARKER_FOUND")


def _verify_xz_integrity(archive_bytes: bytes) -> None:
    total = 0
    try:
        with lzma.LZMAFile(io.BytesIO(archive_bytes), "rb") as stream:
            while chunk := stream.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_TAR_BYTES:
                    raise BundleError("BUNDLE_TAR_TOO_LARGE")
    except (EOFError, lzma.LZMAError, OSError):
        raise BundleError("BUNDLE_XZ_OR_TAR_INVALID") from None


def _git(repo: Path, *args: str) -> bytes:
    try:
        return subprocess.run(["git", "-C", str(repo), *args], check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    except (OSError, subprocess.CalledProcessError):
        raise BundleError("BUNDLE_GIT_READ_FAILED") from None


def _git_files(repo: Path, commit: str) -> dict[str, bytes]:
    """Прочитать чистый commit, только его regular-файлы платформы, и проверить байты."""
    if _git(repo, "status", "--porcelain", "--untracked-files=all"):
        raise BundleError("BUNDLE_WORKTREE_DIRTY")
    entries = _git(repo, "ls-tree", "-rz", "--full-tree", commit)
    selected: list[tuple[str, str]] = []
    for raw in entries.split(b"\0"):
        if not raw:
            continue
        header, raw_path = raw.split(b"\t", 1)
        mode, kind, object_id = header.decode("ascii").split()
        relative = os.fsdecode(raw_path)
        if not relative.startswith(PLATFORM_PREFIX) and relative not in POSTIZ_OVERLAY:
            continue
        _safe_path(relative)
        if kind != "blob" or mode not in {"100644", "100755"}:
            raise BundleError("BUNDLE_UNSUPPORTED_GIT_OBJECT")
        selected.append((relative, object_id))
    if not any(name.startswith(PLATFORM_PREFIX) for name, _ in selected):
        raise BundleError("BUNDLE_PLATFORM_SOURCE_MISSING")
    try:
        batch = subprocess.run(
            ["git", "-C", str(repo), "cat-file", "--batch"], check=True,
            input="".join(object_id + "\n" for _, object_id in selected).encode("ascii"),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        raise BundleError("BUNDLE_GIT_READ_FAILED") from None
    files: dict[str, bytes] = {}
    offset = 0
    for relative, object_id in selected:
        newline = batch.find(b"\n", offset)
        if newline < 0:
            raise BundleError("BUNDLE_GIT_READ_FAILED")
        actual_id, kind, size_text = batch[offset:newline].decode("ascii").split()
        size = int(size_text)
        start = newline + 1
        end = start + size
        if actual_id != object_id or kind != "blob" or end >= len(batch) or batch[end:end + 1] != b"\n":
            raise BundleError("BUNDLE_GIT_READ_FAILED")
        content = batch[start:end]
        _scan_bytes(content)
        files[relative] = content
        offset = end + 1
    if offset != len(batch):
        raise BundleError("BUNDLE_GIT_READ_FAILED")
    return files


def _zip_source(path: Path) -> tuple[dict[str, bytes], str]:
    """Проверить закреплённый ZIP, его пути, размер и обе версии пакета 0.15.28."""
    try:
        archive_bytes = _read_regular_bounded(
            path, MAX_ARCHIVE_BYTES, too_large_code="BUNDLE_PINNED_SOURCE_TOO_LARGE")
    except BundleError as error:
        if str(error) == "BUNDLE_INPUT_UNREADABLE":
            raise BundleError("BUNDLE_PINNED_SOURCE_MISSING") from None
        raise
    return _zip_source_bytes(archive_bytes)


def _zip_source_bytes(archive_bytes: bytes) -> tuple[dict[str, bytes], str]:
    """Parse one already-bounded pinned ZIP byte string and return its contents/digest."""
    if len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise BundleError("BUNDLE_PINNED_SOURCE_TOO_LARGE")
    digest = _sha(archive_bytes)
    if digest != PINNED_SOURCE_SHA256:
        raise BundleError("BUNDLE_PINNED_SOURCE_HASH_MISMATCH")
    result: dict[str, bytes] = {}
    seen: set[str] = set()
    try:
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            members = archive.infolist()
            if len(members) > MAX_FILES:
                raise BundleError("BUNDLE_FILE_COUNT_LIMIT")
            for member in members:
                relative = member.filename
                if relative.endswith("/"):
                    relative = relative[:-1]
                _safe_path(relative)
                if relative in seen:
                    raise BundleError("BUNDLE_DUPLICATE_PATH")
                seen.add(relative)
                mode = (member.external_attr >> 16) & 0xFFFF
                file_type = stat.S_IFMT(mode)
                if member.is_dir():
                    if file_type not in (0, stat.S_IFDIR):
                        raise BundleError("BUNDLE_UNSUPPORTED_ARCHIVE_MEMBER")
                    continue
                if file_type not in (0, stat.S_IFREG):
                    raise BundleError("BUNDLE_UNSUPPORTED_ZIP_MEMBER")
                if member.file_size > MAX_TOTAL_BYTES:
                    raise BundleError("BUNDLE_MEMBER_SIZE_INVALID")
                content = archive.read(member)
                if len(content) != member.file_size:
                    raise BundleError("BUNDLE_MEMBER_SIZE_INVALID")
                _scan_bytes(content)
                if relative in result:
                    raise BundleError("BUNDLE_DUPLICATE_PATH")
                result[relative] = content
    except (OSError, EOFError, zipfile.BadZipFile, RuntimeError):
        raise BundleError("BUNDLE_PINNED_SOURCE_INVALID") from None
    if not result:
        raise BundleError("BUNDLE_PINNED_SOURCE_EMPTY")
    _validate_pinned_version(result)
    return result, digest


def _validate_pinned_version(files: dict[str, bytes]) -> None:
    """Проверить наличие обоих файлов версии и разобрать их без traceback."""
    try:
        project = tomllib.loads(files["pyproject.toml"].decode("utf-8"))
        package_version = ast.literal_eval(
            next(line.split("=", 1)[1].strip() for line in
                 files["src/max_postiz_agent/__init__.py"].decode("utf-8").splitlines()
                 if line.startswith("__version__ ="))
        )
    except (KeyError, UnicodeError, StopIteration, SyntaxError, ValueError):
        raise BundleError("BUNDLE_PINNED_VERSION_INVALID") from None
    project_info = project.get("project")
    if not isinstance(project_info, dict):
        raise BundleError("BUNDLE_PINNED_VERSION_INVALID")
    if (project_info.get("version") != PACKAGE_VERSION or package_version != PACKAGE_VERSION):
        raise BundleError("BUNDLE_PINNED_VERSION_MISMATCH")


def _add_parents(names: set[str], name: str) -> None:
    parent = PurePosixPath(name).parent
    while parent.as_posix() != ".":
        names.add(parent.as_posix())
        parent = parent.parent


def _rename_noreplace(source: Path, destination: Path) -> None:
    """Переименовать каталог атомарно, отказав при любом уже занятом target."""
    if os.name == "nt":
        # Windows MoveFile/rename fails if the destination already exists.
        os.rename(source, destination)
        return
    if os.name != "posix" or not hasattr(ctypes.CDLL(None), "renameat2"):
        raise BundleError("BUNDLE_ATOMIC_NOREPLACE_UNSUPPORTED")
    libc = ctypes.CDLL(None, use_errno=True)
    renameat2 = libc.renameat2
    renameat2.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p,
                          ctypes.c_uint)
    renameat2.restype = ctypes.c_int
    result = renameat2(-100, os.fsencode(source), -100, os.fsencode(destination), 1)
    if result == 0:
        return
    error = ctypes.get_errno()
    if error == errno.EEXIST:
        raise FileExistsError(error, os.strerror(error), str(destination))
    if error in {errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP}:
        raise BundleError("BUNDLE_ATOMIC_NOREPLACE_UNSUPPORTED")
    raise OSError(error, os.strerror(error), str(destination))


def _write_tar(path: Path, files: dict[str, bytes], epoch: int) -> int:
    """Записать отсортированный tar.xz с фиксированными владельцем и временем."""
    dirs: set[str] = set()
    for name in files:
        _add_parents(dirs, name)
    with tarfile.open(path, "w:xz", format=tarfile.PAX_FORMAT,
                      preset=6) as archive:
        for name in sorted(dirs):
            info = tarfile.TarInfo(name + "/")
            info.type = tarfile.DIRTYPE
            info.mode = 0o755
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mtime = epoch
            archive.addfile(info)
        for name in sorted(files):
            data = files[name]
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mtime = epoch
            import io

            archive.addfile(info, io.BytesIO(data))
    size = path.stat().st_size
    if size > MAX_ARCHIVE_BYTES:
        path.unlink(missing_ok=True)
        raise BundleError("BUNDLE_ARCHIVE_TOO_LARGE")
    return size


def build_bundle(repo: Path, output: Path, *, source_archive: Path | None = None) -> dict[str, Any]:
    """Собрать архив из чистого HEAD и source snapshot 0.15.28.

    Создаёт `.tar.xz` и JSON-квитанцию рядом, отказывает при существующих
    файлах и удаляет частичные результаты после ошибки.
    """
    repo = repo.resolve()
    commit = _git(repo, "rev-parse", "HEAD").decode("ascii").strip()
    source_path = (repo / PINNED_SOURCE_RELATIVE) if source_archive is None else source_archive
    try:
        archive_input = _read_regular_bounded(
            source_path, MAX_ARCHIVE_BYTES, too_large_code="BUNDLE_PINNED_SOURCE_TOO_LARGE")
    except BundleError as error:
        if str(error) == "BUNDLE_INPUT_UNREADABLE":
            raise BundleError("BUNDLE_PINNED_SOURCE_MISSING") from None
        raise
    pinned, pinned_sha = _zip_source_bytes(archive_input)
    overlay = _git_files(repo, commit)
    files = dict(pinned)
    nested = {NESTED_SOURCE_PREFIX + name: content for name, content in pinned.items()}
    combined = {**files, **nested}
    collision = combined.keys() & overlay.keys()
    if collision - POSTIZ_OVERLAY:
        raise BundleError("BUNDLE_PATH_COLLISION")
    if not POSTIZ_OVERLAY.issubset(overlay):
        raise BundleError("BUNDLE_POSTIZ_OVERLAY_MISSING")
    combined[PINNED_SOURCE_RELATIVE.as_posix()] = archive_input
    combined.update(overlay)
    if len(combined) > MAX_FILES or sum(map(len, combined.values())) > MAX_TOTAL_BYTES:
        raise BundleError("BUNDLE_CONTENT_LIMIT")
    records = [{"path": name, "size": len(content), "sha256": _sha(content),
                "origin": "platform-branch" if name in overlay
                else "pinned-0.15.28-source"}
               for name, content in sorted(combined.items())]
    internal = {
        "format": BUNDLE_FORMAT,
        "package_version": PACKAGE_VERSION,
        "platform_commit": commit,
        "pinned_source_archive_sha256": pinned_sha,
        "file_count": len(records),
        "total_bytes": sum(row["size"] for row in records),
        "files": records,
    }
    combined[INTERNAL_MANIFEST] = _canonical(internal) + b"\n"
    output = output.resolve()
    sidecar = output.with_suffix(output.suffix + ".manifest.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    epoch = int(_git(repo, "show", "-s", "--format=%ct", commit).decode("ascii").strip())
    lock_path = output.with_suffix(output.suffix + ".lock")
    try:
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise BundleError("BUNDLE_OUTPUT_RESERVED") from None
    except OSError:
        raise BundleError("BUNDLE_OUTPUT_RESERVATION_FAILED") from None
    archive_temp: Path | None = None
    sidecar_temp: Path | None = None
    published_archive = False
    published_sidecar = False
    try:
        os.write(lock_fd, f"pid={os.getpid()} commit={commit}\n".encode("ascii"))
        os.fsync(lock_fd)
        if output.exists() or sidecar.exists():
            raise BundleError("BUNDLE_OUTPUT_EXISTS")
        with tempfile.NamedTemporaryFile(dir=output.parent, prefix=".source-bundle-",
                                         suffix=".archive.partial", delete=False) as temp:
            archive_temp = Path(temp.name)
        with tempfile.NamedTemporaryFile(dir=output.parent, prefix=".source-bundle-",
                                         suffix=".sidecar.partial", delete=False) as temp:
            sidecar_temp = Path(temp.name)
        _write_tar(archive_temp, combined, epoch)
        archive_digest = _sha(archive_temp.read_bytes())
        manifest_bytes = combined[INTERNAL_MANIFEST]
        with tarfile.open(archive_temp, "r:xz") as built_archive:
            member_count = len(built_archive.getmembers())
        sidecar_data = {
            "format": "multifunctional-platform-source-bundle-receipt-v1",
            "archive_name": output.name,
            "archive_size": archive_temp.stat().st_size,
            "archive_sha256": archive_digest,
            "member_count": member_count,
            "platform_commit": commit,
            "package_version": PACKAGE_VERSION,
            "pinned_source_archive_sha256": pinned_sha,
            "internal_manifest_sha256": _sha(manifest_bytes),
        }
        with sidecar_temp.open("wb") as stream:
            stream.write(_canonical(sidecar_data) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        # Publish the receipt first; the archive is the final commit marker.
        # Hard-link creation is exclusive and cannot overwrite another build.
        os.link(sidecar_temp, sidecar)
        published_sidecar = True
        sidecar_temp.unlink()
        sidecar_temp = None
        os.link(archive_temp, output)
        published_archive = True
        archive_temp.unlink()
        archive_temp = None
    except Exception as error:
        if archive_temp is not None:
            archive_temp.unlink(missing_ok=True)
        if sidecar_temp is not None:
            sidecar_temp.unlink(missing_ok=True)
        if published_archive:
            output.unlink(missing_ok=True)
        if published_sidecar:
            sidecar.unlink(missing_ok=True)
        if isinstance(error, BundleError):
            raise
        if isinstance(error, OSError):
            raise BundleError("BUNDLE_OUTPUT_PUBLISH_FAILED") from None
        raise
    finally:
        os.close(lock_fd)
        lock_path.unlink(missing_ok=True)
    return sidecar_data


def verify_bundle(archive_path: Path, sidecar_path: Path, *, expected_commit: str,
                  expected_sha256: str,
                  extract_to: Path | None = None) -> dict[str, Any]:
    """Проверить commit, пакет, xz, состав и хеш каждого файла.

    Если задан `extract_to`, он должен отсутствовать; извлекаются только
    проверенные обычные файлы. Возвращает digest и число проверенных файлов.
    """
    archive_bytes = _read_regular_bounded(
        archive_path, MAX_ARCHIVE_BYTES, too_large_code="BUNDLE_ARCHIVE_TOO_LARGE")
    sidecar_bytes = _read_regular_bounded(
        sidecar_path, MAX_SIDECAR_BYTES, too_large_code="BUNDLE_SIDECAR_TOO_LARGE")
    try:
        sidecar = _json_without_duplicate_keys(sidecar_bytes)
    except (UnicodeError, json.JSONDecodeError, ValueError):
        raise BundleError("BUNDLE_RECEIPT_INVALID") from None
    if not isinstance(sidecar, dict):
        raise BundleError("BUNDLE_RECEIPT_INVALID")
    if (not isinstance(expected_sha256, str) or not _HEX_SHA256.fullmatch(expected_sha256)
            or _sha(archive_bytes) != expected_sha256):
        raise BundleError("BUNDLE_EXPECTED_HASH_MISMATCH")
    if _sha(archive_bytes) != sidecar.get("archive_sha256"):
        raise BundleError("BUNDLE_ARCHIVE_HASH_MISMATCH")
    if (set(sidecar) != {"format", "archive_name", "archive_size", "archive_sha256",
                         "member_count", "platform_commit", "package_version",
                         "pinned_source_archive_sha256", "internal_manifest_sha256"}
            or sidecar.get("format") != "multifunctional-platform-source-bundle-receipt-v1"
            or sidecar.get("archive_name") != archive_path.name
            or type(sidecar.get("archive_size")) is not int
            or sidecar.get("archive_size") != len(archive_bytes)
            or type(sidecar.get("member_count")) is not int
            or not isinstance(sidecar.get("archive_sha256"), str)
            or not _HEX_SHA256.fullmatch(sidecar["archive_sha256"])
            or not isinstance(sidecar.get("internal_manifest_sha256"), str)
            or not _HEX_SHA256.fullmatch(sidecar["internal_manifest_sha256"])
            or sidecar.get("platform_commit") != expected_commit
            or sidecar.get("package_version") != PACKAGE_VERSION
            or sidecar.get("pinned_source_archive_sha256") != PINNED_SOURCE_SHA256):
        raise BundleError("BUNDLE_RECEIPT_INVALID")
    _verify_xz_integrity(archive_bytes)
    files: dict[str, bytes] = {}
    seen: set[str] = set()
    dirs: set[str] = set()
    try:
        with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:xz") as archive:
            members = archive.getmembers()
            if len(members) != sidecar.get("member_count") or len(members) > MAX_FILES * 2:
                raise BundleError("BUNDLE_MEMBER_COUNT_MISMATCH")
            for member in members:
                name = member.name[:-1] if member.isdir() and member.name.endswith("/") else member.name
                _safe_path(name)
                if name in seen:
                    raise BundleError("BUNDLE_DUPLICATE_PATH")
                seen.add(name)
                if member.isdir():
                    dirs.add(name)
                    continue
                if not member.isfile() or member.issym() or member.islnk():
                    raise BundleError("BUNDLE_UNSUPPORTED_ARCHIVE_MEMBER")
                file = archive.extractfile(member)
                if file is None:
                    raise BundleError("BUNDLE_MEMBER_UNREADABLE")
                content = file.read(MAX_TOTAL_BYTES + 1)
                if len(content) != member.size or len(content) > MAX_TOTAL_BYTES:
                    raise BundleError("BUNDLE_MEMBER_SIZE_INVALID")
                _scan_bytes(content)
                files[name] = content
    except (OSError, EOFError, lzma.LZMAError, tarfile.TarError):
        raise BundleError("BUNDLE_XZ_OR_TAR_INVALID") from None
    internal_bytes = files.pop(INTERNAL_MANIFEST, None)
    if internal_bytes is None or _sha(internal_bytes) != sidecar.get("internal_manifest_sha256"):
        raise BundleError("BUNDLE_INTERNAL_MANIFEST_INVALID")
    try:
        internal = _json_without_duplicate_keys(internal_bytes)
    except (UnicodeError, json.JSONDecodeError, ValueError):
        raise BundleError("BUNDLE_INTERNAL_MANIFEST_INVALID") from None
    if not isinstance(internal, dict):
        raise BundleError("BUNDLE_INTERNAL_MANIFEST_INVALID")
    if (internal.get("format") not in (BUNDLE_FORMAT, LEGACY_BUNDLE_FORMAT)
            or set(internal) != {"format", "package_version", "platform_commit",
                                 "pinned_source_archive_sha256", "file_count", "total_bytes", "files"}
            or internal.get("package_version") != PACKAGE_VERSION
            or internal.get("platform_commit") != expected_commit
            or internal.get("pinned_source_archive_sha256") != PINNED_SOURCE_SHA256
            or type(internal.get("total_bytes")) is not int):
        raise BundleError("BUNDLE_INTERNAL_MANIFEST_INVALID")
    rows = internal.get("files")
    if (not isinstance(rows, list) or type(internal.get("file_count")) is not int
            or internal["file_count"] != len(rows)):
        raise BundleError("BUNDLE_FILE_SET_MISMATCH")
    if internal["format"] == BUNDLE_FORMAT:
        if not POSTIZ_OVERLAY.issubset(files):
            raise BundleError("BUNDLE_POSTIZ_OVERLAY_MISSING")
        if _sha(files.get(PINNED_SOURCE_RELATIVE.as_posix(), b"")) != PINNED_SOURCE_SHA256:
            raise BundleError("BUNDLE_PINNED_SOURCE_HASH_MISMATCH")
    row_paths: list[str] = []
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"path", "size", "sha256", "origin"}
                or not isinstance(row.get("path"), str)
                or type(row.get("size")) is not int or not 0 <= row["size"] <= MAX_TOTAL_BYTES
                or not isinstance(row.get("sha256"), str)
                or not _HEX_SHA256.fullmatch(row["sha256"])
                or row.get("origin") not in {"platform-branch", "pinned-0.15.28-source"}):
            raise BundleError("BUNDLE_MANIFEST_INVALID")
        _safe_path(row["path"])
        branch_file = row["path"].startswith(PLATFORM_PREFIX) or (
            internal["format"] == BUNDLE_FORMAT and row["path"] in POSTIZ_OVERLAY
        )
        expected_origin = "platform-branch" if branch_file else "pinned-0.15.28-source"
        if row["origin"] != expected_origin or row["path"] in row_paths:
            raise BundleError("BUNDLE_MANIFEST_INVALID")
        row_paths.append(row["path"])
    if set(files) != set(row_paths):
        raise BundleError("BUNDLE_FILE_SET_MISMATCH")
    total = 0
    for row in rows:
        name = row["path"]
        _safe_path(name)
        content = files[name]
        if row.get("size") != len(content) or row.get("sha256") != _sha(content):
            raise BundleError("BUNDLE_FILE_HASH_MISMATCH")
        total += len(content)
    if (internal.get("total_bytes") != total or total > MAX_TOTAL_BYTES
            or len(files) > MAX_FILES):
        raise BundleError("BUNDLE_CONTENT_LIMIT")
    expected_dirs: set[str] = set()
    for name in files:
        _add_parents(expected_dirs, name)
    if dirs != expected_dirs:
        raise BundleError("BUNDLE_DIRECTORY_SET_MISMATCH")
    _validate_pinned_version(files)
    if extract_to is not None:
        destination = extract_to.resolve()
        if destination.exists():
            raise BundleError("BUNDLE_EXTRACTION_TARGET_EXISTS")
        if not destination.parent.is_dir():
            raise BundleError("BUNDLE_EXTRACTION_PARENT_MISSING")
        stage: Path | None = None
        try:
            stage = Path(tempfile.mkdtemp(prefix=f".{destination.name}.stage-",
                                          dir=destination.parent))
            for name, content in sorted(files.items()):
                target = stage.joinpath(*PurePosixPath(name).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
            _rename_noreplace(stage, destination)
            stage = None
        except FileExistsError:
            import shutil

            if stage is not None:
                shutil.rmtree(stage, ignore_errors=True)
            raise BundleError("BUNDLE_EXTRACTION_TARGET_EXISTS") from None
        except BundleError:
            import shutil

            if stage is not None:
                shutil.rmtree(stage, ignore_errors=True)
            raise
        except OSError:
            import shutil

            if stage is not None:
                shutil.rmtree(stage, ignore_errors=True)
            raise BundleError("BUNDLE_EXTRACTION_FAILED") from None
    return {"state": "verified", "file_count": len(files), "total_bytes": total,
            "platform_commit": expected_commit, "package_version": PACKAGE_VERSION,
            "archive_sha256": sidecar["archive_sha256"]}


def main(argv: list[str] | None = None) -> int:
    """Выполнить CLI build/verify и вывести JSON; архивный код не запускается."""
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    build = subparsers.add_parser("build")
    build.add_argument("--repo", type=Path, default=Path.cwd())
    build.add_argument("--output", type=Path, required=True)
    verify = subparsers.add_parser("verify")
    verify.add_argument("--archive", type=Path, required=True)
    verify.add_argument("--sidecar", type=Path, required=True)
    verify.add_argument("--expected-commit", required=True)
    verify.add_argument("--expected-sha256", required=True,
                        help="checksum received independently from the bundle and sidecar")
    verify.add_argument("--extract-to", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            result = build_bundle(args.repo, args.output)
        else:
            result = verify_bundle(args.archive, args.sidecar,
                                   expected_commit=args.expected_commit,
                                   expected_sha256=args.expected_sha256,
                                   extract_to=args.extract_to)
    except BundleError as error:
        print(json.dumps({"state": "rejected", "code": str(error)}, separators=(",", ":")))
        return 2
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
