"""Offline, read-only image preflight for the separate eight-service E1 candidate.

This verifies independently pinned image receipts before issuing only
``docker image inspect``. It never builds, pulls, creates, or starts containers
and does not authorize E1 or E8 execution.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from functools import lru_cache
import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import time
from typing import Any, Callable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[2]
EXPECTED_SERVICES = frozenset({
    "editorial-api", "editorial-db", "editorial-integration", "elasticsearch",
    "postiz", "postiz-db", "redis", "temporal",
})
EXPECTED_SOURCES = frozenset({"compose.postiz-runtime.yaml", "compose.editorial-runtime.yaml"})
TRUST_PINS_PATH = Path("/run/secrets/e1-image-trust-pins.json")
TRUST_MOUNT = Path("/run/secrets")
MAX_BYTES = 64 * 1024
MAX_INSPECT_STDOUT_BYTES = 256
INSPECT_TIMEOUT_SECONDS = 15
HASH_RE = re.compile(r"[a-f0-9]{64}\Z")
IMAGE_RE = re.compile(r"[^\s@]+@sha256:([a-f0-9]{64})\Z")
ID_RE = re.compile(r"sha256:[a-f0-9]{64}\Z")
PIN_FIELDS = {
    "schema_version", "key_id", "public_key_pem_b64", "public_key_sha256",
    "policy_sha256", "docker_cli_sha256",
}


class RuntimePreflightError(ValueError):
    """Stable safe error code; never includes secrets or subprocess output."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _fail(code: str) -> None:
    raise RuntimePreflightError(code)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


@lru_cache(maxsize=1)
def _e8_auth_primitives():
    """Load the established bounded parser/canonical encoder without copying them."""
    path = ROOT / "deployment" / "e8" / "a22n_create_authorization.py"
    spec = importlib.util.spec_from_file_location("_e8_a22n_auth_primitives", path)
    if spec is None or spec.loader is None:
        _fail("E1_PREFLIGHT_PRIMITIVES_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception:
        _fail("E1_PREFLIGHT_PRIMITIVES_UNAVAILABLE")
    return module


def _parse(raw: bytes, code: str) -> dict[str, Any]:
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_BYTES:
        _fail(code)
    try:
        value = _e8_auth_primitives().parse_authorization_json(raw)
    except Exception as exc:
        if isinstance(exc, RuntimePreflightError):
            raise
        _fail(code)
    if not isinstance(value, dict):
        _fail(code)
    return value


def _schema(value: dict[str, Any]) -> None:
    try:
        schema = json.loads(Path(__file__).with_name("image-receipt.schema.json").read_bytes())
        errors = list(Draft202012Validator(schema, format_checker=None).iter_errors(value))
    except (OSError, ValueError, RecursionError):
        _fail("E1_PREFLIGHT_SCHEMA_UNAVAILABLE")
    if errors:
        _fail("E1_PREFLIGHT_RECEIPT_INVALID")


def _mount_readonly_exact(fd: int) -> bool:
    """Require the fd's exact /run/secrets mount to be readonly, not an ancestor."""
    try:
        fdinfo = Path(f"/proc/self/fdinfo/{fd}").read_text(encoding="ascii")
        mount_id = next(line.split(":", 1)[1].strip() for line in fdinfo.splitlines() if line.startswith("mnt_id:"))
        rows = Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines()
        matches = []
        for row in rows:
            left, separator, right = row.partition(" - ")
            fields = left.split()
            if separator and len(fields) >= 6 and fields[0] == mount_id:
                matches.append((fields[4], fields[5].split(","), right.split()))
        return len(matches) == 1 and matches[0][0] == str(TRUST_MOUNT) and "ro" in matches[0][1]
    except (OSError, StopIteration, IndexError):
        return False


def _trusted_pins() -> dict[str, Any]:
    if os.name != "posix" or TRUST_PINS_PATH.parent != TRUST_MOUNT:
        _fail("E1_PREFLIGHT_TRUST_PINS_UNAVAILABLE")
    fd = None
    try:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(TRUST_PINS_PATH, flags)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o222
                or info.st_size > MAX_BYTES or not _mount_readonly_exact(fd)):
            _fail("E1_PREFLIGHT_TRUST_PINS_INVALID")
        raw = os.read(fd, MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            _fail("E1_PREFLIGHT_TRUST_PINS_INVALID")
        pins = _parse(raw, "E1_PREFLIGHT_TRUST_PINS_INVALID")
    except RuntimePreflightError:
        raise
    except OSError:
        _fail("E1_PREFLIGHT_TRUST_PINS_UNAVAILABLE")
    finally:
        if fd is not None:
            os.close(fd)
    if set(pins) != PIN_FIELDS or pins.get("schema_version") != 1:
        _fail("E1_PREFLIGHT_TRUST_PINS_INVALID")
    if any(not isinstance(pins.get(key), str) for key in PIN_FIELDS - {"schema_version"}):
        _fail("E1_PREFLIGHT_TRUST_PINS_INVALID")
    if any(not HASH_RE.fullmatch(pins[key]) for key in (
        "public_key_sha256", "policy_sha256", "docker_cli_sha256",
    )):
        _fail("E1_PREFLIGHT_TRUST_PINS_INVALID")
    try:
        pem = base64.b64decode(pins["public_key_pem_b64"], validate=True)
        public = serialization.load_pem_public_key(pem)
        if not isinstance(public, Ed25519PublicKey):
            _fail("E1_PREFLIGHT_TRUST_PINS_INVALID")
        raw_key = public.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    except (ValueError, TypeError):
        _fail("E1_PREFLIGHT_TRUST_PINS_INVALID")
    if _sha(raw_key) != pins["public_key_sha256"]:
        _fail("E1_PREFLIGHT_TRUST_PINS_INVALID")
    pins["public_key"] = public
    return pins


def _parse_time(value: Any) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        _fail("E1_PREFLIGHT_RECEIPT_INVALID")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        _fail("E1_PREFLIGHT_RECEIPT_INVALID")
    if parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        _fail("E1_PREFLIGHT_RECEIPT_INVALID")
    return parsed


def _utc_now() -> datetime:
    """Use the system UTC clock; callers cannot supply or override expiry time."""
    return datetime.now(timezone.utc)


def _verify_receipt(raw: bytes, pins: dict[str, Any], *, service: str,
                    image: str, compose_sha: str, sources: dict[str, bytes],
                    instance: str, project: str, now: datetime) -> dict[str, Any]:
    envelope = _parse(raw, "E1_PREFLIGHT_RECEIPT_INVALID")
    _schema(envelope)
    payload = envelope["payload"]
    if envelope["policy_sha256"] != pins["policy_sha256"] or envelope["signature"]["key_id"] != pins["key_id"]:
        _fail("E1_PREFLIGHT_RECEIPT_TRUST_MISMATCH")
    if _parse_time(payload["expires_at"]) <= now:
        _fail("E1_PREFLIGHT_RECEIPT_EXPIRED")
    expected_source_hashes = {name: _sha(data) for name, data in sources.items()}
    expected = {
        "approval": "approved", "service": service, "image": image,
        "image_digest": IMAGE_RE.fullmatch(image).group(1),
        "agent_version": "0.15.28", "instance_id": instance, "project": project,
        "merged_compose_sha256": compose_sha, "compose_sources": expected_source_hashes,
    }
    if any(payload.get(name) != value for name, value in expected.items()):
        _fail("E1_PREFLIGHT_RECEIPT_BINDING_MISMATCH")
    try:
        unsigned = {key: value for key, value in envelope.items() if key != "signature"}
        signature = base64.b64decode(envelope["signature"]["value"], validate=True)
        if len(signature) != 64:
            _fail("E1_PREFLIGHT_SIGNATURE_INVALID")
        canonical = _e8_auth_primitives().canonical_bytes(unsigned)
        pins["public_key"].verify(signature, canonical)
    except (InvalidSignature, ValueError, TypeError, KeyError):
        _fail("E1_PREFLIGHT_SIGNATURE_INVALID")
    if not ID_RE.fullmatch(payload["local_image_id"]):
        _fail("E1_PREFLIGHT_RECEIPT_INVALID")
    return payload


def _validate_static(*, merged_compose_json: bytes, source_inputs: dict[str, bytes],
                     receipts: dict[str, bytes], instance_id: str, project: str,
                     now: datetime, pins: dict[str, Any]) -> dict[str, str]:
    if (not isinstance(source_inputs, dict) or set(source_inputs) != EXPECTED_SOURCES
            or any(not isinstance(value, bytes) for value in source_inputs.values())
            or not isinstance(receipts, dict)
            or any(not isinstance(value, bytes) for value in receipts.values())):
        _fail("E1_PREFLIGHT_INPUTS_INVALID")
    compose = _parse(merged_compose_json, "E1_PREFLIGHT_COMPOSE_INVALID")
    services = compose.get("services")
    if not isinstance(services, dict) or set(services) != EXPECTED_SERVICES or set(receipts) != EXPECTED_SERVICES:
        _fail("E1_PREFLIGHT_SERVICE_SET_MISMATCH")
    if compose.get("name") != project or not project or not instance_id:
        _fail("E1_PREFLIGHT_TARGET_MISMATCH")
    compose_sha = _sha(merged_compose_json)
    expected_ids: dict[str, str] = {}
    for service in sorted(EXPECTED_SERVICES):
        config = services[service]
        image = config.get("image") if isinstance(config, dict) else None
        match = IMAGE_RE.fullmatch(image) if isinstance(image, str) else None
        if match is None:
            _fail("E1_PREFLIGHT_IMAGE_NOT_IMMUTABLE")
        payload = _verify_receipt(
            receipts[service], pins, service=service, image=image, compose_sha=compose_sha,
            sources=source_inputs, instance=instance_id, project=project, now=now,
        )
        expected_ids[service] = payload["local_image_id"]
    return expected_ids


def _docker_environment() -> dict[str, str]:
    return {
        "PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "LANG": "C",
        "DOCKER_HOST": "unix:///var/run/docker.sock", "DOCKER_CONFIG": "/nonexistent",
    }


def _docker_argv(image: str) -> list[str]:
    return ["/usr/bin/docker", "image", "inspect", "--format", "{{.Id}}", image]


def _docker_exec_binding(fd: int) -> dict[str, Any]:
    """Execute through the already-hashed descriptor, never reopen the path."""
    return {"executable": f"/proc/self/fd/{fd}", "pass_fds": (fd,)}


def _open_pinned_docker_cli(pins: dict[str, Any]) -> int:
    """Open and hash the fixed root-owned CLI, returning the same fd for exec."""
    fd: int | None = None
    try:
        fd = os.open("/usr/bin/docker", os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0))
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022):
            _fail("E1_PREFLIGHT_DOCKER_CLI_UNTRUSTED")
        digest = hashlib.sha256()
        while chunk := os.read(fd, 1024 * 1024):
            digest.update(chunk)
    except RuntimePreflightError:
        if fd is not None:
            os.close(fd)
        raise
    except OSError:
        if fd is not None:
            os.close(fd)
        _fail("E1_PREFLIGHT_DOCKER_UNAVAILABLE")
    if digest.hexdigest() != pins["docker_cli_sha256"]:
        os.close(fd)
        _fail("E1_PREFLIGHT_DOCKER_CLI_PIN_MISMATCH")
    return fd


def _inspect_image(image: str, docker_fd: int) -> str:
    if os.name != "posix":
        _fail("E1_PREFLIGHT_DOCKER_UNAVAILABLE")
    process: subprocess.Popen[bytes] | None = None
    try:
        binding = _docker_exec_binding(docker_fd)
        process = subprocess.Popen(
            _docker_argv(image), executable=binding["executable"],
            shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=_docker_environment(), close_fds=True, pass_fds=binding["pass_fds"],
        )
        output = _read_bounded_stdout(process)
        if process.wait(timeout=INSPECT_TIMEOUT_SECONDS) != 0:
            _fail("E1_PREFLIGHT_DOCKER_INSPECT_FAILED")
    except RuntimePreflightError:
        raise
    except (OSError, subprocess.TimeoutExpired, ValueError):
        if process is not None and process.poll() is None:
            process.kill()
            process.wait()
        _fail("E1_PREFLIGHT_DOCKER_INSPECT_FAILED")
    finally:
        if process is not None and process.stdout is not None:
            process.stdout.close()
    try:
        image_id = output.decode("ascii", errors="strict").strip()
    except UnicodeError:
        _fail("E1_PREFLIGHT_DOCKER_INSPECT_INVALID")
    if not ID_RE.fullmatch(image_id):
        _fail("E1_PREFLIGHT_DOCKER_INSPECT_INVALID")
    return image_id


def _read_bounded_stdout(process: Any, *, timeout_seconds: float = INSPECT_TIMEOUT_SECONDS) -> bytes:
    if process.stdout is None:
        _fail("E1_PREFLIGHT_DOCKER_INSPECT_INVALID")
    selector = selectors.DefaultSelector()
    output = bytearray()
    try:
        selector.register(process.stdout, selectors.EVENT_READ)
        deadline = time.monotonic() + timeout_seconds
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                process.kill()
                process.wait()
                _fail("E1_PREFLIGHT_DOCKER_INSPECT_FAILED")
            chunk = os.read(process.stdout.fileno(), MAX_INSPECT_STDOUT_BYTES + 1 - len(output))
            if not chunk:
                break
            output.extend(chunk)
            if len(output) > MAX_INSPECT_STDOUT_BYTES:
                process.kill()
                process.wait()
                _fail("E1_PREFLIGHT_DOCKER_OUTPUT_TOO_LARGE")
        return bytes(output)
    finally:
        selector.close()


def _validate_current(*, merged_compose_json: bytes, source_inputs: dict[str, bytes],
                      receipts: dict[str, bytes], instance_id: str, project: str,
                      pins: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    moment = _utc_now()
    if moment.utcoffset() != timezone.utc.utcoffset(moment):
        _fail("E1_PREFLIGHT_CLOCK_INVALID")
    expected_ids = _validate_static(
        merged_compose_json=merged_compose_json, source_inputs=source_inputs,
        receipts=receipts, instance_id=instance_id, project=project, now=moment, pins=pins,
    )
    return _parse(merged_compose_json, "E1_PREFLIGHT_COMPOSE_INVALID"), expected_ids


def _compare_inspected_images(compose: dict[str, Any], expected_ids: dict[str, str],
                              inspector: Callable[[str], str]) -> None:
    for service in sorted(EXPECTED_SERVICES):
        image = compose["services"][service]["image"]
        if inspector(image) != expected_ids[service]:
            _fail("E1_PREFLIGHT_LOCAL_IMAGE_ID_MISMATCH")


def runtime_preflight(*, merged_compose_json: bytes, source_inputs: dict[str, bytes],
                      receipts: dict[str, bytes], instance_id: str, project: str) -> dict[str, Any]:
    """Run pinned read-only Docker inspect; output is informational, never authority."""
    pins = _trusted_pins()
    compose, expected_ids = _validate_current(
        merged_compose_json=merged_compose_json, source_inputs=source_inputs,
        receipts=receipts, instance_id=instance_id, project=project, pins=pins,
    )
    docker_fd = _open_pinned_docker_cli(pins)
    try:
        _compare_inspected_images(
            compose, expected_ids, lambda image: _inspect_image(image, docker_fd),
        )
    finally:
        os.close(docker_fd)
    return {
        "status": "all_e1_images_locally_inspected_informational_only",
        "services": sorted(EXPECTED_SERVICES), "instance_id": instance_id, "project": project,
        "agent_version": "0.15.28",
    }


def _runtime_preflight_with_test_inspector(*, merged_compose_json: bytes,
                                           source_inputs: dict[str, bytes],
                                           receipts: dict[str, bytes], instance_id: str,
                                           project: str, inspector: Callable[[str], str]) -> dict[str, Any]:
    """Private unit-test seam; reports synthetic evidence, never live inspection."""
    pins = _trusted_pins()
    compose, expected_ids = _validate_current(
        merged_compose_json=merged_compose_json, source_inputs=source_inputs,
        receipts=receipts, instance_id=instance_id, project=project, pins=pins,
    )
    _compare_inspected_images(compose, expected_ids, inspector)
    return {
        "status": "synthetic_inspection_only_not_live",
        "services": sorted(EXPECTED_SERVICES), "instance_id": instance_id,
        "project": project, "agent_version": "0.15.28",
    }
