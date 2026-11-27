"""Запустить image/video byte QA в ограниченном одноразовом Docker-контейнере."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from media_asset_adapter import adapt_c05_media_asset


class MediaQADockerError(ValueError):
    """Stable failure code without leaking filesystem or subprocess details."""


_IMAGE_ID = re.compile(r"^sha256:[a-f0-9]{64}$")
_MAX_RECEIPT_BYTES = 256 * 1024
_READ_RECEIPT = (
    "import os,stat,sys; p='/run/output/qa-receipt.json'; "
    "fd=os.open(p,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)); "
    "f=os.fdopen(fd,'rb'); "
    "(sys.exit(3) if not stat.S_ISREG(os.fstat(f.fileno()).st_mode) else None); "
    "data=f.read(262145); "
    "(sys.exit(4) if len(data)>262144 else None); sys.stdout.buffer.write(data)"
)


def _host_identity() -> tuple[int, int] | None:
    if os.name != "posix" or not hasattr(os, "getuid") or os.getuid() == 0:
        return None
    return os.getuid(), os.getgid()


def _read_receipt(path: Path) -> dict[str, Any]:
    try:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError
            payload = stream.read(256 * 1024 + 1)
        if len(payload) > 256 * 1024:
            raise ValueError
        receipt = json.loads(payload.decode("utf-8"))
        if not isinstance(receipt, dict):
            raise ValueError
        return receipt
    except Exception:
        raise MediaQADockerError("MEDIA_QA_RECEIPT_INVALID") from None


def run_isolated(
    *,
    image_id: str,
    c05_record: dict[str, Any],
    content: bytes,
    width: int,
    height: int,
    validate_contract: Callable[[dict[str, Any]], None],
    docker_executable: str = "docker",
    timeout_seconds: int = 180,
) -> dict[str, Any]:
    """Проверить точные финализированные C05 bytes в одноразовом контейнере.

    Принимаются согласованные C05 receipt/content для PNG/JPEG либо MP4. Образ
    передаёт вызывающий код после доверенной проверки его immutable ID. Host-side
    Docker CLI запускает контейнер без сети, с read-only rootfs и ограниченными
    правами; приложению Docker socket и engine credentials не нужны. Возвращается
    QA evidence для review, не разрешение на публикацию; неподдержанный host,
    образ, C05 receipt или ошибка запуска дают ``MediaQADockerError``.
    """
    if (not isinstance(image_id, str) or not _IMAGE_ID.fullmatch(image_id)
            or not isinstance(docker_executable, str) or not docker_executable
            or type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 600
            or not isinstance(content, bytes) or not content
            or type(width) is not int or width < 1 or type(height) is not int or height < 1
            or width * height > 100_000_000 or len(content) > 100 * 1024 * 1024):
        raise MediaQADockerError("MEDIA_QA_CONFIGURATION_INVALID")
    identity = _host_identity()
    if identity is None:
        raise MediaQADockerError("MEDIA_QA_HOST_IDENTITY_UNSUPPORTED")
    env = {key: value for key, value in os.environ.items()
           if key not in {"DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"}}
    prefix = [docker_executable, "--context", "default"]
    try:
        record = json.loads(json.dumps(c05_record, ensure_ascii=False, allow_nan=False))
        asset = record["asset"]
        metadata = record["metadata"]
        size = record["byte_length"]
        mime = record["media_type"]
        kind = "image" if metadata["kind"] == "photo" else "video" if metadata["kind"] == "video" else None
        allowed_types = {"image/png", "image/jpeg"} if kind == "image" else {"video/mp4"}
        if (record["integrity"] != "verified" or kind is None
                or metadata["scope"] != "preparation" or asset["revision"] < 1
                or size != len(content) or asset["sha256"] != hashlib.sha256(content).hexdigest()
                or mime not in allowed_types or (kind == "image" and len(content) > 10 * 1024 * 1024)):
            raise ValueError
    except Exception:
        raise MediaQADockerError("C05_RECORD_INVALID") from None
    reference = {key: asset[key] for key in ("asset_id", "revision", "sha256")}
    candidate = {**reference, "media_type": mime, "byte_length": size,
                 "width": width, "height": height}
    if kind == "video":
        candidate["duration_seconds"] = None
    try:
        with tempfile.TemporaryDirectory(prefix="media-qa-docker-") as directory:
            root = Path(directory)
            input_dir, output_dir = root / "input", root / "output"
            input_dir.mkdir(mode=0o700)
            output_dir.mkdir(mode=0o700)
            (input_dir / "candidate.json").write_text(
                json.dumps({"kind": kind, "candidate": candidate}, sort_keys=True,
                           separators=(",", ":")), encoding="utf-8")
            (input_dir / "asset.bin").write_bytes(content)
            for path in input_dir.iterdir():
                os.chmod(path, 0o400)
            os.chmod(input_dir, 0o500)
            os.chmod(output_dir, 0o700)
            endpoint = subprocess.run(
                [*prefix, "context", "inspect", "default", "--format", "{{.Endpoints.docker.Host}}"],
                check=True, capture_output=True, text=True, timeout=15, env=env,
            )
            if not endpoint.stdout.strip().startswith("unix://"):
                raise MediaQADockerError("MEDIA_QA_REMOTE_DOCKER_REJECTED")
            inspect = subprocess.run(
                [*prefix, "image", "inspect", image_id, "--format", "{{.Id}}"],
                check=True, capture_output=True, text=True, timeout=30, env=env,
            )
            if inspect.stdout.strip() != image_id:
                raise MediaQADockerError("MEDIA_QA_IMAGE_ID_MISMATCH")
            command = [
                *prefix, "create", "--rm", "--pull=never", "--network=none",
                "--tmpfs", f"/tmp:rw,noexec,nosuid,nodev,size=256m,uid={identity[0]},gid={identity[1]}",  # noqa: S108
                "--tmpfs", f"/run/output:rw,noexec,nosuid,nodev,size=1m,uid={identity[0]},gid={identity[1]}",  # noqa: S108
                "--read-only",
                "--cap-drop=ALL", "--security-opt", "no-new-privileges:true",
                "--pids-limit=64", "--memory=2g", "--cpus=2",
                f"--user={identity[0]}:{identity[1]}",
                "--mount", f"type=bind,src={input_dir.resolve()},dst=/run/media,readonly",
                "--entrypoint", "/bin/sleep", image_id, str(timeout_seconds + 90),
            ]
            created = subprocess.run(command, check=True, capture_output=True, text=True,
                                     timeout=30, env=env)
            container_id = created.stdout.strip()
            if not re.fullmatch(r"[a-f0-9]{64}", container_id):
                raise MediaQADockerError("MEDIA_QA_CONTAINER_ID_INVALID")
            try:
                subprocess.run([*prefix, "start", container_id], check=True, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=30, env=env)
                # Docker discards container tmpfs mounts on exit; read the receipt before PID 1 stops.
                subprocess.run([*prefix, "exec", container_id, "/opt/venv/bin/python", "-m", "media_qa_runner"],
                               check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=timeout_seconds, env=env)
                try:
                    receipt_result = subprocess.run(
                        [*prefix, "exec", container_id, "/opt/venv/bin/python", "-c", _READ_RECEIPT],
                        check=True, capture_output=True, timeout=30, env=env,
                    )
                except subprocess.CalledProcessError:
                    raise MediaQADockerError("MEDIA_QA_RECEIPT_INVALID") from None
                if not 1 <= len(receipt_result.stdout) <= _MAX_RECEIPT_BYTES:
                    raise MediaQADockerError("MEDIA_QA_RECEIPT_INVALID")
                receipt_path = output_dir / "qa-receipt.json"
                with receipt_path.open("xb") as stream:
                    stream.write(receipt_result.stdout)
                    stream.flush()
                    os.fsync(stream.fileno())
            finally:
                subprocess.run([*prefix, "rm", "--force", container_id], check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=30, env=env)
            receipt_path = output_dir / "qa-receipt.json"
            qa = _read_receipt(receipt_path)
            result = adapt_c05_media_asset(record, qa, validate_contract=validate_contract)
            return {"asset_ref": reference, "qa_result": qa, "adapted": result}
    except MediaQADockerError:
        raise
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        raise MediaQADockerError("MEDIA_QA_CONTAINER_FAILED") from None


def make_executor(
    *, image_id: str, validate_contract: Callable[[dict[str, Any]], None],
    docker_executable: str = "docker", timeout_seconds: int = 180,
) -> Callable[[dict[str, Any], bytes, int, int], dict[str, Any]]:
    """Build the callback accepted by ``generated_media_c05_qa``.

    The resulting callable has the exact `(C05 record, bytes, width, height)`
    signature and returns only the raw QA envelope after container verification.
    """
    def execute(record: dict[str, Any], content: bytes, width: int, height: int) -> dict[str, Any]:
        return run_isolated(
            image_id=image_id, c05_record=record, content=content, width=width,
            height=height, validate_contract=validate_contract,
            docker_executable=docker_executable, timeout_seconds=timeout_seconds,
        )["qa_result"]

    return execute
