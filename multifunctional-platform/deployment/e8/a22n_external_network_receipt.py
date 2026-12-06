"""Verify paired signed receipts for an externally owned A22 control network.

This module validates artifacts only. It does not inspect Docker, create a
network, authorize execution, or change the canonical prestart gate.
"""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import sys
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from jsonschema import Draft202012Validator, FormatChecker

from strict_json import loads as strict_json_loads


_POLICY_SCHEMA = Path(__file__).with_name("a22n-external-network-policy.schema.json")
_RECEIPT_SCHEMA = Path(__file__).with_name("a22n-external-network-receipt.schema.json")
_SHA256 = re.compile(r"[a-f0-9]{64}\Z")
_MAX_POLICY_BYTES = 512 * 1024
_MAX_RECEIPT_BYTES = 1024 * 1024
_MAX_KEY_BYTES = 64 * 1024
_MAX_JSON_DEPTH = 64


class ExternalNetworkReceiptError(ValueError):
    """Stable safe error code for malformed or untrusted receipt evidence."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _fail(code: str) -> None:
    raise ExternalNetworkReceiptError(code)


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical_json(value: dict[str, Any]) -> bytes:
    try:
        return json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError):
        _fail("A22N_EXT_NET_CANONICAL_JSON_INVALID")


def _check_json_depth(raw: bytes) -> None:
    depth = 0
    in_string = False
    escaped = False
    for byte in raw:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 0x5C:
                escaped = True
            elif byte == 0x22:
                in_string = False
            continue
        if byte == 0x22:
            in_string = True
        elif byte in (0x7B, 0x5B):
            depth += 1
            if depth > _MAX_JSON_DEPTH:
                _fail("A22N_EXT_NET_JSON_DEPTH_EXCEEDED")
        elif byte in (0x7D, 0x5D):
            depth -= 1


def _parse_document(raw: bytes, *, limit: int, code: str) -> dict[str, Any]:
    if not isinstance(raw, bytes) or not raw or len(raw) > limit:
        _fail(code)
    try:
        _check_json_depth(raw)
        value = strict_json_loads(raw)
    except ExternalNetworkReceiptError:
        raise
    except RecursionError:
        _fail("A22N_EXT_NET_JSON_DEPTH_EXCEEDED")
    except (ValueError, UnicodeError, json.JSONDecodeError):
        _fail(code)
    if not isinstance(value, dict):
        _fail(code)
    return value


def _schema_validate(value: dict[str, Any], schema_path: Path, code: str) -> None:
    try:
        schema = strict_json_loads(schema_path.read_bytes())
        errors = list(Draft202012Validator(
            schema, format_checker=FormatChecker(),
        ).iter_errors(value))
    except RecursionError:
        _fail("A22N_EXT_NET_JSON_DEPTH_EXCEEDED")
    except (OSError, ValueError, UnicodeError):
        _fail("A22N_EXT_NET_SCHEMA_UNAVAILABLE")
    if errors:
        _fail(code)


def _parse_utc(value: Any, code: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        _fail(code)
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        _fail(code)
    if parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        _fail(code)
    return parsed


def _public_key(raw: bytes, policy: dict[str, Any]) -> Ed25519PublicKey:
    if not isinstance(raw, bytes) or len(raw) > _MAX_KEY_BYTES:
        _fail("A22N_EXT_NET_PUBLIC_KEY_INVALID")
    try:
        loaded = serialization.load_pem_public_key(raw)
    except (ValueError, TypeError):
        _fail("A22N_EXT_NET_PUBLIC_KEY_INVALID")
    if not isinstance(loaded, Ed25519PublicKey):
        _fail("A22N_EXT_NET_PUBLIC_KEY_INVALID")
    raw_key = loaded.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    if _sha256(raw_key) != policy["public_key_sha256"]:
        _fail("A22N_EXT_NET_PUBLIC_KEY_PIN_MISMATCH")
    return loaded


def _verify_signature(receipt: dict[str, Any], key: Ed25519PublicKey, key_id: str) -> None:
    envelope = receipt["signature"]
    if envelope["algorithm"] != "Ed25519" or envelope["key_id"] != key_id:
        _fail("A22N_EXT_NET_RECEIPT_SIGNATURE_INVALID")
    try:
        signature = base64.b64decode(envelope["value"], validate=True)
        if len(signature) != 64:
            _fail("A22N_EXT_NET_RECEIPT_SIGNATURE_INVALID")
        unsigned = {name: value for name, value in receipt.items() if name != "signature"}
        key.verify(signature, _canonical_json(unsigned))
    except (InvalidSignature, ValueError, TypeError):
        _fail("A22N_EXT_NET_RECEIPT_SIGNATURE_INVALID")


def _validate_policy(policy: dict[str, Any], now: datetime) -> None:
    _schema_validate(policy, _POLICY_SCHEMA, "A22N_EXT_NET_POLICY_INVALID")
    issued = _parse_utc(policy["issued_at"], "A22N_EXT_NET_POLICY_TIME_INVALID")
    expires = _parse_utc(policy["expires_at"], "A22N_EXT_NET_POLICY_TIME_INVALID")
    if not issued <= now < expires:
        _fail("A22N_EXT_NET_POLICY_STALE")
    owner = policy["owner"]
    news = policy["news"]
    owner_services = owner["service_allowlist"]
    if (set(owner_services) != set(owner["service_image_ids"])
            or len(owner_services) != len(set(owner_services))):
        _fail("A22N_EXT_NET_POLICY_SERVICE_SET_INVALID")
    if owner["compose_project"] == news["compose_project"]:
        _fail("A22N_EXT_NET_POLICY_PROJECT_COLLISION")
    if policy["network"]["compose_owner_external"] is not False:
        _fail("A22N_EXT_NET_POLICY_NETWORK_INVALID")
    if policy["network"]["compose_news_external"] is not True:
        _fail("A22N_EXT_NET_POLICY_NETWORK_INVALID")
    if policy["network"]["docker_internal"] is not True:
        _fail("A22N_EXT_NET_POLICY_NETWORK_INVALID")


def _receipt_scope(receipt: dict[str, Any], policy: dict[str, Any], policy_pin: str) -> None:
    owner = policy["owner"]
    news = policy["news"]
    expected_owner = {
        "compose_project": owner["compose_project"],
        "service_allowlist": owner["service_allowlist"],
        "compose_sha256": owner["compose_sha256"],
    }
    expected_news = {
        "instance_id": news["instance_id"],
        "compose_project": news["compose_project"],
        "compose_sha256": news["compose_sha256"],
        "lock_sha256": news["lock_sha256"],
    }
    if (receipt["policy_sha256"] != policy_pin
            or receipt["pair_id"] != policy["policy_id"]
            or receipt["owner"] != expected_owner
            or receipt["news"] != expected_news
            or receipt["host"]["host_id"] != policy["host_id"]):
        _fail("A22N_EXT_NET_RECEIPT_SCOPE_MISMATCH")
    if receipt["network"]["compose"] != {
        "owner_external": policy["network"]["compose_owner_external"],
        "news_external": policy["network"]["compose_news_external"],
    }:
        _fail("A22N_EXT_NET_COMPOSE_OWNERSHIP_MISMATCH")
    docker = receipt["network"]["docker"]
    expected_docker = {
        "name": policy["network"]["name"],
        "driver": policy["network"]["driver"],
        "internal": policy["network"]["docker_internal"],
        "options": policy["network"]["options"],
        "ipam": policy["network"]["ipam"],
    }
    actual_docker = {key: docker[key] for key in expected_docker}
    if actual_docker != expected_docker:
        _fail("A22N_EXT_NET_NETWORK_PROPERTIES_MISMATCH")


def _ipam_entries(ipam: dict[str, Any]) -> list[tuple[Any, Any, frozenset[Any]]]:
    entries = []
    for row in ipam["config"]:
        subnet_text = row["subnet"]
        gateway_text = row["gateway"]
        range_text = row["ip_range"]
        aux_text = row["aux_addresses"]
        if subnet_text is None:
            if gateway_text is not None or range_text is not None or aux_text:
                _fail("A22N_EXT_NET_IPAM_POLICY_INVALID")
            continue
        try:
            subnet = ipaddress.ip_network(subnet_text, strict=False)
            allocation_range = (
                ipaddress.ip_network(range_text, strict=False)
                if range_text is not None else None
            )
            if allocation_range is not None and (
                allocation_range.version != subnet.version
                or not allocation_range.subnet_of(subnet)
            ):
                _fail("A22N_EXT_NET_IPAM_POLICY_INVALID")
            reserved = set()
            values = ([gateway_text] if gateway_text is not None else []) + list(aux_text.values())
            for value in values:
                address = ipaddress.ip_address(value)
                if address.version != subnet.version or address not in subnet:
                    _fail("A22N_EXT_NET_IPAM_POLICY_INVALID")
                reserved.add(address)
        except ValueError:
            _fail("A22N_EXT_NET_IPAM_POLICY_INVALID")
        entries.append((subnet, allocation_range, frozenset(reserved)))
    return entries


def _validate_endpoint_ip(address: Any, entries, *, family: int) -> None:
    if not address:
        return
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        _fail("A22N_EXT_NET_ENDPOINT_ADDRESS_INVALID")
    if parsed.version != family:
        _fail("A22N_EXT_NET_ENDPOINT_ADDRESS_INVALID")
    family_entries = [entry for entry in entries if entry[0].version == family]
    if not family_entries:
        _fail("A22N_EXT_NET_ENDPOINT_IPAM_SUBNET_MISSING")
    subnet_matches = 0
    allocation_matches = 0
    for subnet, allocation_range, reserved in family_entries:
        if parsed not in subnet:
            continue
        subnet_matches += 1
        if (parsed == subnet.network_address
                or (family == 4 and parsed == subnet.broadcast_address)
                or parsed in reserved):
            _fail("A22N_EXT_NET_ENDPOINT_IP_RESERVED")
        if allocation_range is None or parsed in allocation_range:
            allocation_matches += 1
    if allocation_matches > 1:
        _fail("A22N_EXT_NET_ENDPOINT_IPAM_AMBIGUOUS")
    if allocation_matches == 0:
        if subnet_matches:
            _fail("A22N_EXT_NET_ENDPOINT_IPAM_RANGE_MISMATCH")
        _fail("A22N_EXT_NET_ENDPOINT_IPAM_SUBNET_MISMATCH")


def _endpoint_map(
    receipt: dict[str, Any], policy: dict[str, Any], *, stage: str,
) -> dict[tuple[str, str], dict[str, Any]]:
    owner = policy["owner"]
    news = policy["news"]
    owner_services = set(owner["service_allowlist"])
    owner_project = owner["compose_project"]
    news_project = news["compose_project"]
    news_images = news["service_image_ids"]
    expected_news_services = set(news_images)
    mapped: dict[tuple[str, str], dict[str, Any]] = {}
    container_ids: set[str] = set()
    endpoint_ids: set[str] = set()
    addresses: set[str] = set()
    macs: set[str] = set()
    container_names: set[str] = set()
    ipam_entries = _ipam_entries(policy["network"]["ipam"])
    for endpoint in receipt["endpoints"]:
        project = endpoint["compose_project"]
        service = endpoint["service"]
        key = (project, service)
        if key in mapped:
            _fail("A22N_EXT_NET_ENDPOINT_SERVICE_DUPLICATE")
        if (endpoint["container_id"] in container_ids
                or endpoint["endpoint_id"] in endpoint_ids
                or endpoint["mac_address"] in macs
                or endpoint["container_name"] in container_names):
            _fail("A22N_EXT_NET_ENDPOINT_IDENTITY_DUPLICATE")
        try:
            ipv4 = str(ipaddress.ip_address(endpoint["ipv4_address"]))
            ipv6 = (
                str(ipaddress.ip_address(endpoint["ipv6_address"]))
                if endpoint["ipv6_address"] else ""
            )
        except ValueError:
            _fail("A22N_EXT_NET_ENDPOINT_ADDRESS_INVALID")
        _validate_endpoint_ip(ipv4, ipam_entries, family=4)
        _validate_endpoint_ip(ipv6, ipam_entries, family=6)
        for address in (ipv4, ipv6):
            if not address:
                continue
            if address in addresses:
                _fail("A22N_EXT_NET_ENDPOINT_IDENTITY_DUPLICATE")
            addresses.add(address)
        container_ids.add(endpoint["container_id"])
        endpoint_ids.add(endpoint["endpoint_id"])
        macs.add(endpoint["mac_address"])
        container_names.add(endpoint["container_name"])
        mapped[key] = endpoint

    actual_keys = set(mapped)
    owner_keys = {(owner["compose_project"], service) for service in owner_services}
    news_keys = {(news["compose_project"], service) for service in expected_news_services}
    if stage == "precreate":
        if any(project == news_project or (project != owner_project and service in expected_news_services)
               for project, service in actual_keys):
            _fail("A22N_EXT_NET_CANDIDATE_ATTACHED_PRECREATE")
        if actual_keys != owner_keys:
            _fail("A22N_EXT_NET_PRECREATE_OWNER_BASELINE_MISMATCH")
    else:
        expected_keys = owner_keys | news_keys
        if actual_keys - expected_keys:
            _fail("A22N_EXT_NET_UNEXPECTED_ENDPOINT")
        if actual_keys != expected_keys:
            _fail("A22N_EXT_NET_POSTCREATE_ENDPOINTS_INCOMPLETE")

    for (project, service), endpoint in mapped.items():
        if project == owner_project:
            image_map = owner["service_image_ids"]
        elif project == news_project:
            image_map = news_images
        else:
            _fail("A22N_EXT_NET_UNEXPECTED_ENDPOINT")
        if endpoint["image_id"] != image_map.get(service):
            _fail("A22N_EXT_NET_ENDPOINT_LOCK_MISMATCH")
    return mapped


def _verified_policy(policy_bytes: bytes, policy_sha256: str, public_key_pem: bytes, now: datetime):
    if now.utcoffset() is None:
        _fail("A22N_EXT_NET_VERIFICATION_TIME_INVALID")
    policy = _parse_document(policy_bytes, limit=_MAX_POLICY_BYTES, code="A22N_EXT_NET_POLICY_INVALID")
    if not isinstance(policy_sha256, str) or not _SHA256.fullmatch(policy_sha256):
        _fail("A22N_EXT_NET_POLICY_PIN_INVALID")
    if _sha256(policy_bytes) != policy_sha256:
        _fail("A22N_EXT_NET_POLICY_PIN_MISMATCH")
    _validate_policy(policy, now)
    return policy, _public_key(public_key_pem, policy)


def verify_precreate_receipt(
    *, policy_bytes: bytes, policy_sha256: str, precreate_bytes: bytes,
    public_key_pem: bytes, now: datetime | None = None,
) -> dict[str, Any]:
    """Verify a signed owner baseline before NEWS endpoints can exist."""
    now = now or datetime.now(timezone.utc)
    policy, key = _verified_policy(policy_bytes, policy_sha256, public_key_pem, now)
    precreate = _parse_document(precreate_bytes, limit=_MAX_RECEIPT_BYTES, code="A22N_EXT_NET_RECEIPT_INVALID")
    _schema_validate(precreate, _RECEIPT_SCHEMA, "A22N_EXT_NET_RECEIPT_INVALID")
    _verify_signature(precreate, key, policy["key_id"])
    _receipt_scope(precreate, policy, policy_sha256)
    if precreate["stage"] != "precreate" or precreate["precreate_receipt_sha256"] is not None:
        _fail("A22N_EXT_NET_RECEIPT_PAIR_MISMATCH")
    observed = _parse_utc(precreate["host"]["observed_at"], "A22N_EXT_NET_RECEIPT_TIME_INVALID")
    issued = _parse_utc(policy["issued_at"], "A22N_EXT_NET_POLICY_TIME_INVALID")
    if not issued <= observed <= now:
        _fail("A22N_EXT_NET_RECEIPT_TIME_INVALID")
    if (now - observed).total_seconds() > policy["max_receipt_age_seconds"]:
        _fail("A22N_EXT_NET_RECEIPT_STALE")
    owner = _endpoint_map(precreate, policy, stage="precreate")
    return {
        "status": "signed_precreate_baseline_consistent",
        "verification_scope": "artifact_signature_and_policy_consistency_only_not_runtime_acceptance",
        "policy_sha256": policy_sha256,
        "precreate_receipt_sha256": _sha256(precreate_bytes),
        "host_id": policy["host_id"],
        "network_id": precreate["network"]["docker"]["id"],
        "owner_endpoints": len(owner),
    }


def verify_receipt_pair(
    *, policy_bytes: bytes, policy_sha256: str,
    precreate_bytes: bytes, postcreate_bytes: bytes,
    public_key_pem: bytes, now: datetime | None = None,
) -> dict[str, Any]:
    """Verify a policy-pinned, signed precreate/postcreate receipt pair.

    A successful result establishes signed artifact consistency only. It does
    not query Docker or establish that a signer observed truthful runtime state.
    """
    now = now or datetime.now(timezone.utc)
    policy, key = _verified_policy(policy_bytes, policy_sha256, public_key_pem, now)
    precreate = _parse_document(
        precreate_bytes, limit=_MAX_RECEIPT_BYTES, code="A22N_EXT_NET_RECEIPT_INVALID",
    )
    postcreate = _parse_document(
        postcreate_bytes, limit=_MAX_RECEIPT_BYTES, code="A22N_EXT_NET_RECEIPT_INVALID",
    )
    for receipt in (precreate, postcreate):
        _schema_validate(receipt, _RECEIPT_SCHEMA, "A22N_EXT_NET_RECEIPT_INVALID")
        _verify_signature(receipt, key, policy["key_id"])
        _receipt_scope(receipt, policy, policy_sha256)
    if (precreate["stage"] != "precreate" or postcreate["stage"] != "postcreate"
            or precreate["precreate_receipt_sha256"] is not None
            or postcreate["precreate_receipt_sha256"] != _sha256(precreate_bytes)):
        _fail("A22N_EXT_NET_RECEIPT_PAIR_MISMATCH")

    issued = _parse_utc(policy["issued_at"], "A22N_EXT_NET_POLICY_TIME_INVALID")
    expires = _parse_utc(policy["expires_at"], "A22N_EXT_NET_POLICY_TIME_INVALID")
    pre_at = _parse_utc(precreate["host"]["observed_at"], "A22N_EXT_NET_RECEIPT_TIME_INVALID")
    post_at = _parse_utc(postcreate["host"]["observed_at"], "A22N_EXT_NET_RECEIPT_TIME_INVALID")
    if not issued <= pre_at <= post_at <= expires or post_at > now:
        _fail("A22N_EXT_NET_RECEIPT_TIME_INVALID")
    age = (now - post_at).total_seconds()
    pre_age = (now - pre_at).total_seconds()
    if (age > policy["max_receipt_age_seconds"]
            or pre_age > policy["max_receipt_age_seconds"]
            or (post_at - pre_at).total_seconds() > policy["max_pair_gap_seconds"]):
        _fail("A22N_EXT_NET_RECEIPT_STALE")

    pre_owner = _endpoint_map(precreate, policy, stage="precreate")
    post_all = _endpoint_map(postcreate, policy, stage="postcreate")
    post_owner = {
        key: value for key, value in post_all.items()
        if key[0] == policy["owner"]["compose_project"]
    }
    if precreate["network"]["docker"]["id"] != postcreate["network"]["docker"]["id"]:
        _fail("A22N_EXT_NET_NETWORK_ID_CHANGED")
    if precreate["network"] != postcreate["network"]:
        _fail("A22N_EXT_NET_NETWORK_DRIFT")
    if pre_owner != post_owner:
        _fail("A22N_EXT_NET_OWNER_ENDPOINT_DRIFT")

    return {
        "status": "signed_receipt_pair_consistent",
        "verification_scope": "artifact_signature_and_policy_consistency_only_not_runtime_acceptance",
        "policy_sha256": policy_sha256,
        "precreate_receipt_sha256": _sha256(precreate_bytes),
        "postcreate_receipt_sha256": _sha256(postcreate_bytes),
        "host_id": policy["host_id"],
        "network_id": precreate["network"]["docker"]["id"],
        "owner_endpoints": len(pre_owner),
        "news_endpoints": len(post_all) - len(post_owner),
    }


def _read_bounded(path: Path, limit: int, code: str) -> bytes:
    """Read a bounded regular file without following a symlink/reparse point."""
    if limit < 0:
        _fail(code)
    if os.name == "nt":
        return _read_windows_regular(path, limit, code)
    return _read_posix_regular(path, limit, code)


def _file_identity(st) -> tuple[int, int, int, int, int, int]:
    return (
        st.st_dev, st.st_ino, st.st_mode, st.st_size,
        st.st_mtime_ns, st.st_ctime_ns,
    )


def _windows_open_identity(st) -> tuple[int, int, int, int, int]:
    """Identity fields stable across Windows path-stat and opened-handle APIs."""
    return st.st_dev, st.st_ino, st.st_mode, st.st_size, st.st_mtime_ns


def _read_fd_regular(fd: int, limit: int, code: str) -> bytes:
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            _fail("A22N_EXT_NET_INPUT_NOT_REGULAR")
        if before.st_size > limit:
            _fail("A22N_EXT_NET_INPUT_TOO_LARGE")
        chunks = []
        total = 0
        while total <= limit:
            chunk = os.read(fd, min(64 * 1024, limit + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
        if total > limit:
            _fail("A22N_EXT_NET_INPUT_TOO_LARGE")
        after = os.fstat(fd)
    except ExternalNetworkReceiptError:
        raise
    except OSError:
        _fail(code)
    raw = b"".join(chunks)
    if _file_identity(before) != _file_identity(after) or len(raw) != after.st_size:
        _fail("A22N_EXT_NET_INPUT_CHANGED")
    return raw


def _read_posix_regular(path: Path, limit: int, code: str) -> bytes:
    # Reuse the canonical builder's openat/O_NOFOLLOW walk. Receipt inputs may
    # be arbitrary local paths, so the root is `/`; the helper still rejects
    # symlinked components and fails closed if dirfd primitives are absent.
    absolute = Path(os.path.abspath(os.fspath(path)))
    if not absolute.is_absolute() or not absolute.anchor:
        _fail("A22N_EXT_NET_INPUT_PATH_INVALID")
    from a22n_canonical_prestart import CanonicalPrestartError, _open_host_path

    descriptor = None
    try:
        descriptor, opened, _mapped = _open_host_path(
            str(absolute), Path("/"), "A22N_EXT_NET_INPUT_PATH_UNSAFE",
        )
        if not stat.S_ISREG(opened.st_mode):
            _fail("A22N_EXT_NET_INPUT_NOT_REGULAR")
        raw = _read_fd_regular(descriptor, limit, code)
        # Rewalk after reading so path replacement during the read cannot make
        # an unlinked/stale object appear to be the requested CLI input.
        check_fd, check_info, _mapped = _open_host_path(
            str(absolute), Path("/"), "A22N_EXT_NET_INPUT_CHANGED",
        )
        try:
            if _file_identity(check_info) != _file_identity(os.fstat(descriptor)):
                _fail("A22N_EXT_NET_INPUT_CHANGED")
        finally:
            os.close(check_fd)
        return raw
    except CanonicalPrestartError as exc:
        if exc.code == "A22N_CANONICAL_SECURE_OPEN_UNAVAILABLE":
            _fail("A22N_EXT_NET_SECURE_OPEN_UNAVAILABLE")
        _fail("A22N_EXT_NET_INPUT_PATH_UNSAFE")
    finally:
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                pass


def _windows_is_reparse(st) -> bool:
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    return (stat.S_ISLNK(st.st_mode)
            or bool(getattr(st, "st_file_attributes", 0) & reparse_flag))


def _windows_path_snapshot(path: Path):
    absolute = Path(os.path.abspath(os.fspath(path)))
    if (not absolute.is_absolute() or not absolute.drive.endswith(":")
            or absolute.drive.startswith("\\\\")):
        _fail("A22N_EXT_NET_INPUT_PATH_INVALID")
    current = Path(absolute.anchor)
    snapshot = []
    parts = absolute.parts[1:]
    for index, component in enumerate(parts):
        current = current / component
        try:
            st = current.lstat()
        except OSError:
            _fail("A22N_EXT_NET_INPUT_OPEN_FAILED")
        if _windows_is_reparse(st):
            _fail("A22N_EXT_NET_INPUT_SYMLINK")
        is_final = index == len(parts) - 1
        if (is_final and not stat.S_ISREG(st.st_mode)):
            _fail("A22N_EXT_NET_INPUT_NOT_REGULAR")
        if not is_final and not stat.S_ISDIR(st.st_mode):
            _fail("A22N_EXT_NET_INPUT_PATH_INVALID")
        snapshot.append((str(current), _file_identity(st)))
    if not snapshot:
        _fail("A22N_EXT_NET_INPUT_NOT_REGULAR")
    return absolute, snapshot


def _windows_final_path(handle, kernel32) -> str:
    import ctypes

    buffer = ctypes.create_unicode_buffer(32768)
    length = kernel32.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 0)
    if length <= 0 or length >= len(buffer):
        _fail("A22N_EXT_NET_SECURE_OPEN_UNAVAILABLE")
    result = buffer.value
    if result.startswith("\\\\?\\"):
        result = result[4:]
    return os.path.normcase(os.path.abspath(result))


def _read_windows_regular(path: Path, limit: int, code: str) -> bytes:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    absolute, before_path = _windows_path_snapshot(path)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    )
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.GetFileInformationByHandleEx.argtypes = (
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
    )
    kernel32.GetFileInformationByHandleEx.restype = wintypes.BOOL
    kernel32.GetFinalPathNameByHandleW.argtypes = (
        wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD,
    )
    kernel32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.restype = wintypes.BOOL
    invalid_handle = ctypes.c_void_p(-1).value
    handle = kernel32.CreateFileW(
        str(absolute), 0x80000000, 0x00000001, None, 3, 0x00200000, None,
    )
    if handle == invalid_handle:
        _fail("A22N_EXT_NET_INPUT_OPEN_FAILED")

    class _FileAttributeTagInfo(ctypes.Structure):
        _fields_ = [("FileAttributes", wintypes.DWORD), ("ReparseTag", wintypes.DWORD)]

    descriptor = None
    try:
        info = _FileAttributeTagInfo()
        if not kernel32.GetFileInformationByHandleEx(
            handle, 9, ctypes.byref(info), ctypes.sizeof(info),
        ):
            _fail("A22N_EXT_NET_SECURE_OPEN_UNAVAILABLE")
        if info.FileAttributes & 0x0400:
            _fail("A22N_EXT_NET_INPUT_SYMLINK")
        final_path = Path(_windows_final_path(handle, kernel32))
        try:
            final_info = os.stat(final_path, follow_symlinks=False)
        except OSError:
            _fail("A22N_EXT_NET_SECURE_OPEN_UNAVAILABLE")
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        handle = None
        raw = _read_fd_regular(descriptor, limit, code)
        _, after_path = _windows_path_snapshot(absolute)
        if before_path != after_path:
            _fail("A22N_EXT_NET_INPUT_CHANGED")
        opened_identity = _windows_open_identity(os.fstat(descriptor))
        if (before_path[-1][1][:5] != opened_identity
                or after_path[-1][1][:5] != opened_identity
                or _windows_open_identity(final_info) != opened_identity):
            _fail("A22N_EXT_NET_INPUT_CHANGED")
        return raw
    except ExternalNetworkReceiptError:
        raise
    except (OSError, ValueError, TypeError):
        _fail(code)
    finally:
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                pass
        if handle not in (None, invalid_handle):
            kernel32.CloseHandle(handle)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    verify = subparsers.add_parser("verify", help="verify signed receipt artifacts only")
    verify.add_argument("--policy", type=Path, required=True)
    verify.add_argument("--policy-sha256", required=True)
    verify.add_argument("--precreate", type=Path, required=True)
    verify.add_argument("--postcreate", type=Path, required=True)
    verify.add_argument("--public-key", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = verify_receipt_pair(
            policy_bytes=_read_bounded(args.policy, _MAX_POLICY_BYTES, "A22N_EXT_NET_POLICY_INVALID"),
            policy_sha256=args.policy_sha256,
            precreate_bytes=_read_bounded(args.precreate, _MAX_RECEIPT_BYTES, "A22N_EXT_NET_RECEIPT_INVALID"),
            postcreate_bytes=_read_bounded(args.postcreate, _MAX_RECEIPT_BYTES, "A22N_EXT_NET_RECEIPT_INVALID"),
            public_key_pem=_read_bounded(args.public_key, _MAX_KEY_BYTES, "A22N_EXT_NET_PUBLIC_KEY_INVALID"),
        )
    except ExternalNetworkReceiptError as exc:
        print(exc.code, file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
