"""Fail-closed A22-N create gate.

The shared execution allowlist is empty. VM113 creation is unavailable until a
fresh final capacity measurement and bounded writer isolation are implemented.
The generic legacy candidate remains behind its independent execution gate.
"""

from __future__ import annotations

import hashlib
import errno
import os
import stat
import subprocess
import time
from pathlib import Path
from typing import Any, Protocol

import a22n_create_authorization as authorization
from a22n_execution_gate import require_news_russian_executable_plan


class CreateExecutionError(RuntimeError):
    """Stable refusal before any Docker effect."""


class EffectRunner(Protocol):
    def __call__(
        self, argv: list[str], *, cwd: str, env: dict[str, str], timeout: float
    ) -> Any: ...


CREATE_TIMEOUT_SECONDS = 120.0
RESERVATION_LOCK_TIMEOUT_SECONDS = 5.0
POISON_PATH = Path("/srv/max-postiz-e1/a22n-consume/create-outcome-unknown.poison")


def _verified_payload(raw_authorization: bytes, actual: dict[str, Any]) -> dict[str, Any]:
    """Return the trusted signed payload only after runtime evidence matches it.

    The Ed25519 signer and policy/owner pins are loaded by the authorization
    verifier from its root-owned read-only secret mount. Caller-supplied hash
    arguments are not an independent trust channel and must not be presented
    as one. Image receipt bytes and all other observed evidence are compared
    with the signed payload by ``verify_actual_evidence``.
    """
    signed = authorization.verify_authorization(raw_authorization)
    payload = signed.get("payload") if isinstance(signed, dict) else None
    if (
        not isinstance(payload, dict)
        or signed.get("status") != "signed_payload_validated_not_artifact_verified"
    ):
        raise CreateExecutionError("A22N_EXECUTOR_SIGNED_AUTHORIZATION_UNVERIFIED")
    matched = authorization.verify_actual_evidence(raw_authorization, actual)
    if (
        not isinstance(matched, dict)
        or matched.get("status") != "actual_evidence_matched_not_consumed"
        or matched.get("authorization_id") != payload.get("authorization_id")
    ):
        raise CreateExecutionError("A22N_EXECUTOR_ACTUAL_EVIDENCE_UNVERIFIED")
    return payload


def _exact_command(payload: dict[str, Any]) -> tuple[list[str], str, dict[str, str]]:
    command = payload["create_command"]
    argv = command["argv"]
    services = payload["allowlist"]["services"]
    expected = [
        command["docker_cli_path"],
        "compose",
        "--project-name",
        payload["target"]["project"],
        "--file",
        command["merged_compose_path"],
        "create",
        "--pull",
        "never",
        "--no-build",
        *services,
    ]
    if argv != expected or len(services) != len(set(services)) or not services:
        raise CreateExecutionError("A22N_EXECUTOR_COMMAND_NOT_EXACT_CREATE")
    if any(arg in {"up", "start", "run", "pull", "build", "down", "rm"} for arg in argv):
        raise CreateExecutionError("A22N_EXECUTOR_FORBIDDEN_COMMAND")
    return list(argv), command["cwd"], dict(command["env"])


def _require_atomic_runtime_binding(actual: dict[str, Any]) -> None:
    """Block effects until Compose bytes and daemon socket share an atomic handoff.

    The signed actual-evidence contract contains Compose bytes and a string
    ``daemon_id``, but no immutable descriptor passed to the Compose process and
    no inode-backed Docker socket identity. Re-reading either pathname here
    would only move the TOCTOU window. The current contract therefore cannot
    prove which bytes/daemon Docker will consume; do not consume intent or call
    an effect runner until a reviewed descriptor/socket handoff exists.
    """
    del actual
    raise CreateExecutionError("A22N_EXECUTOR_COMPOSE_AND_DOCKER_SOCKET_BINDING_UNPROVEN")


def _lock_reservation(fd: int) -> str:
    """Acquire an inter-process lock on the marker inode, or fail closed."""
    deadline = time.monotonic() + RESERVATION_LOCK_TIMEOUT_SECONDS
    if os.name == "nt":
        import msvcrt

        while True:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                return "windows"
            except OSError as exc:
                if exc.errno not in {errno.EACCES, errno.EDEADLK, errno.EAGAIN}:
                    raise CreateExecutionError(
                        "A22N_EXECUTOR_RESERVATION_LOCK_UNAVAILABLE"
                    ) from exc
                if time.monotonic() >= deadline:
                    raise CreateExecutionError("A22N_EXECUTOR_RESERVATION_LOCK_TIMEOUT") from exc
                time.sleep(0.025)
    try:
        import fcntl
    except ImportError as exc:
        raise CreateExecutionError("A22N_EXECUTOR_RESERVATION_LOCK_UNAVAILABLE") from exc
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return "posix"
        except OSError as exc:
            if exc.errno not in {errno.EACCES, errno.EAGAIN}:
                raise CreateExecutionError("A22N_EXECUTOR_RESERVATION_LOCK_UNAVAILABLE") from exc
            if time.monotonic() >= deadline:
                raise CreateExecutionError("A22N_EXECUTOR_RESERVATION_LOCK_TIMEOUT") from exc
            time.sleep(0.025)


def _unlock_reservation(fd: int, kind: str) -> None:
    if kind == "windows":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        return
    import fcntl

    fcntl.flock(fd, fcntl.LOCK_UN)


def _named_marker_stat(path: Path, parent_fd: int | None):
    """Stat the marker through its held parent directory when supported."""
    if parent_fd is not None:
        return os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
    return path.lstat()


def _poison_replacement_marker(path: Path, parent_fd: int | None, expected_dev: int) -> None:
    """Poison a newly named regular marker after detecting inode replacement."""
    flags = os.O_WRONLY | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = None
    try:
        fd = (
            os.open(path.name if parent_fd is not None else path, flags, dir_fd=parent_fd)
            if parent_fd is not None
            else os.open(path, flags)
        )
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_dev != expected_dev
            or (os.name != "nt" and (info.st_uid != 0 or info.st_mode & 0o077))
        ):
            return
        data = b"unknown-path-replacement\n"
        if os.write(fd, data) != len(data):
            return
        os.fsync(fd)
    except OSError:
        # A symlink/invalid replacement already fails the next secure open.
        return
    finally:
        if fd is not None:
            os.close(fd)


def _reserve_intent(path: Path, authorization_sha256: str, volume_uuid: str) -> None:
    """Atomically reserve the sole attempt across processes and fsync it."""
    flags = os.O_RDWR | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    directory_fd = None
    fd = None
    try:
        if path.parent != authorization.CONSUME_PRIVATE_DIRECTORY:
            raise CreateExecutionError("A22N_EXECUTOR_POISON_PATH_INVALID")
        _mount, expected_dev, _uuid_dev = authorization._mount_fields(
            volume_uuid,
        )
        parent_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
        if os.name != "nt":
            directory_fd = os.open(path.parent, parent_flags)
        fd = (
            os.open(path.name, flags, dir_fd=directory_fd)
            if directory_fd is not None
            else os.open(path, flags)
        )
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise CreateExecutionError("A22N_EXECUTOR_POISON_PATH_INVALID")
        path_info = _named_marker_stat(path, directory_fd)
        parent_info = os.fstat(directory_fd) if directory_fd is not None else path.parent.lstat()
        if (
            info.st_dev != expected_dev
            or parent_info.st_dev != expected_dev
            or (path_info.st_dev, path_info.st_ino) != (info.st_dev, info.st_ino)
            or not stat.S_ISREG(path_info.st_mode)
            or path.parent.is_symlink()
        ):
            raise CreateExecutionError("A22N_EXECUTOR_POISON_PATH_INVALID")
        if os.name != "nt" and (
            info.st_uid != 0
            or info.st_mode & 0o077
            or parent_info.st_uid != 0
            or parent_info.st_mode & 0o077
        ):
            raise CreateExecutionError("A22N_EXECUTOR_POISON_PATH_INVALID")
        lock_kind = _lock_reservation(fd)
        try:
            marker_byte = os.pread(fd, 1, 0) if hasattr(os, "pread") else _read_one(fd)
            if marker_byte != b"\0":
                raise CreateExecutionError("A22N_EXECUTOR_POISON_PATH_INVALID")
            current_size = os.fstat(fd).st_size
            if current_size != 1:
                raise CreateExecutionError("A22N_EXECUTOR_PRIOR_OUTCOME_UNKNOWN")
            intent = f"intent:{authorization_sha256}\n".encode("ascii")
            if os.write(fd, intent) != len(intent):
                raise CreateExecutionError("A22N_EXECUTOR_OUTCOME_UNKNOWN")
            os.fsync(fd)
            path_after = _named_marker_stat(path, directory_fd)
            if (path_after.st_dev, path_after.st_ino) != (
                info.st_dev,
                info.st_ino,
            ) or not stat.S_ISREG(path_after.st_mode):
                _poison_replacement_marker(path, directory_fd, expected_dev)
                raise CreateExecutionError("A22N_EXECUTOR_MARKER_PATH_CHANGED")
        finally:
            _unlock_reservation(fd, lock_kind)
    except OSError as exc:
        raise CreateExecutionError("A22N_EXECUTOR_OUTCOME_UNKNOWN") from exc
    finally:
        if fd is not None:
            os.close(fd)
        if directory_fd is not None:
            os.close(directory_fd)


def _read_one(fd: int) -> bytes:
    os.lseek(fd, 0, os.SEEK_SET)
    return os.read(fd, 1)


def _subprocess_runner(
    argv: list[str], *, cwd: str, env: dict[str, str], timeout: float
) -> subprocess.CompletedProcess[str]:
    """Run only the already-validated argv without a shell or retries."""
    return subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        shell=False,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _invoke_create_once(
    runner: EffectRunner, argv: list[str], *, cwd: str, env: dict[str, str], authorization_id: str
) -> dict[str, Any]:
    """Invoke a pre-authorized runner once; every result remains unknown."""
    try:
        result = runner(argv, cwd=cwd, env=env, timeout=CREATE_TIMEOUT_SECONDS)
    except Exception as exc:
        raise CreateExecutionError("A22N_EXECUTOR_OUTCOME_UNKNOWN") from exc
    return {
        "status": "unknown_read_only_reconciliation_required",
        "authorization_id": authorization_id,
        "returncode": getattr(result, "returncode", None),
        "stdout_sha256": hashlib.sha256(str(getattr(result, "stdout", "")).encode()).hexdigest(),
        "stderr_sha256": hashlib.sha256(str(getattr(result, "stderr", "")).encode()).hexdigest(),
        "create_calls": 1,
    }


def execute_create_only(
    raw_authorization: bytes,
    actual: dict[str, Any],
    *,
    plan: dict[str, Any],
    effect_runner: EffectRunner | None = None,
) -> dict[str, Any]:
    """Keep the create path blocked until runtime artifacts can be bound atomically.

    The production gate rejects first; an additional unconditional guard
    rejects after evidence validation because the current contract does not
    bind the verified Compose bytes and Docker socket to the paths used by the
    CLI. A future implementation must provide and review that atomic handoff
    before removing the guard. If create is ever enabled, intent must remain
    durable before effect and every process result, including exit zero, stays
    unknown until independent read-only reconciliation.
    """
    require_news_russian_executable_plan(plan)
    payload = _verified_payload(raw_authorization, actual)
    argv, cwd, env = _exact_command(payload)
    _require_atomic_runtime_binding(actual)
    # This pre-provisioned one-shot marker also fences a crash after durable
    # intent but before/inside consume or Docker. It is never cleared here.
    _reserve_intent(
        POISON_PATH, hashlib.sha256(raw_authorization).hexdigest(), payload["target"]["volume_uuid"]
    )
    consumed = authorization.consume_authorization(raw_authorization, actual)
    if consumed.get("status") != "consumed_before_effect_no_executor":
        raise CreateExecutionError("A22N_EXECUTOR_INTENT_NOT_DURABLE")
    runner = effect_runner or _subprocess_runner
    # Exactly one call. Timeouts and all other exceptions remain unknown.
    return _invoke_create_once(
        runner,
        argv,
        cwd=cwd,
        env=env,
        authorization_id=consumed["authorization_id"],
    )


def execute_vm113_create_only(*, plan: dict[str, Any]) -> dict[str, Any]:
    """Refuse VM113 create until a fresh final capacity gate is implemented."""
    require_news_russian_executable_plan(plan)
    raise CreateExecutionError("A22N_EXECUTOR_FINAL_CAPACITY_GATE_UNAVAILABLE")
