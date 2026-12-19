"""Synthetic E8 proof of exact C05 archive copy and isolated restore.

This helper uses the existing C05 export/import/seal APIs. It copies one
unreferenced synthetic asset into a distinct C05 store, verifies the imported
manifest and reads the complete bytes back. It never purges the source asset.
"""

from __future__ import annotations

import argparse
import base64
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from artifact_store import AssetError, VolumeAssetStore
from storage_governance import plan_retention, validate_storage_policy


_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_CHUNK = 256 * 1024
_FIXTURE_MARKER = ".e8-c05-fixture-root.json"
_STORE_MARKER = ".e8-c05-fixture-store.json"


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _filesystem_device(root: Path) -> int:
    """Return the backing device for an already-mounted C05 root."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError("E8_C05_STORE_ROOT_INVALID")
    return root.stat().st_dev


def _is_link_or_junction(path: Path) -> bool:
    junction_check = getattr(path, "is_junction", None)
    return path.is_symlink() or (callable(junction_check) and junction_check())


def _require_fixture_markers(fixture_root: Path, instance_id: str,
                             source_root: Path, archive_root: Path) -> None:
    """Refuse CLI operation outside an explicitly marked disposable fixture tree."""
    if (not isinstance(instance_id, str) or not instance_id.startswith("e8-")
            or not _ID.fullmatch(instance_id) or _is_link_or_junction(fixture_root)
            or not fixture_root.is_dir()):
        raise ValueError("E8_C05_FIXTURE_ROOT_INVALID")
    root = fixture_root.resolve(strict=True)
    marker = root / _FIXTURE_MARKER
    if _is_link_or_junction(marker) or not marker.is_file() or marker.stat().st_size > 1024:
        raise ValueError("E8_C05_FIXTURE_MARKER_INVALID")
    try:
        marker_data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError("E8_C05_FIXTURE_MARKER_INVALID") from None
    if marker_data != {"schema": "e8-c05-fixture-root-v1", "synthetic_only": True}:
        raise ValueError("E8_C05_FIXTURE_MARKER_INVALID")
    expected = {
        "source": root / "stores" / instance_id / "source",
        "archive": root / "stores" / instance_id / "archive",
    }
    supplied = {"source": source_root, "archive": archive_root}
    for role, path in supplied.items():
        if not path.is_dir():
            raise ValueError("E8_C05_STORE_PATH_INVALID")
        expected_path = expected[role]
        if path.resolve(strict=True) != expected_path.resolve(strict=True):
            raise ValueError("E8_C05_STORE_PATH_INVALID")
        relative_parts = expected_path.relative_to(root).parts
        current = root
        for part in relative_parts:
            current = current / part
            if _is_link_or_junction(current):
                raise ValueError("E8_C05_STORE_PATH_INVALID")
        store_marker = path / _STORE_MARKER
        if (_is_link_or_junction(store_marker) or not store_marker.is_file()
                or store_marker.stat().st_size > 1024):
            raise ValueError("E8_C05_STORE_MARKER_INVALID")
        try:
            store_data = json.loads(store_marker.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            raise ValueError("E8_C05_STORE_MARKER_INVALID") from None
        if store_data != {"schema": "e8-c05-store-v1", "synthetic_only": True,
                          "instance_id": instance_id, "role": role}:
            raise ValueError("E8_C05_STORE_MARKER_INVALID")


def _pages(store: VolumeAssetStore, principal: dict[str, Any], checkpoint_id: str) -> tuple[list[dict[str, Any]], str, int]:
    entries: list[dict[str, Any]] = []
    cursor = None
    manifest_sha256 = None
    total = None
    for _ in range(500):
        request: dict[str, Any] = {"checkpoint_id": checkpoint_id, "limit": 20}
        if cursor is not None:
            request["cursor"] = cursor
        page = store.export_manifest(principal, request)
        if (manifest_sha256 is None
                or (manifest_sha256 == page["manifest_sha256"] and total == page["total_revisions"])):
            manifest_sha256 = page["manifest_sha256"]
            total = page["total_revisions"]
        else:
            raise ValueError("E8_C05_MANIFEST_CHANGED")
        entries.extend(page["entries"])
        cursor = page.get("next_cursor")
        if cursor is None:
            if len(entries) != total:
                raise ValueError("E8_C05_MANIFEST_COUNT_MISMATCH")
            if hashlib.sha256(_canonical(entries)).hexdigest() != manifest_sha256:
                raise ValueError("E8_C05_MANIFEST_HASH_MISMATCH")
            return entries, manifest_sha256, total
    raise ValueError("E8_C05_MANIFEST_PAGE_LIMIT")


def _find_entry(entries: list[dict[str, Any]], asset_ref: dict[str, Any]) -> dict[str, Any]:
    matches = [entry for entry in entries
               if isinstance(entry, dict)
               and isinstance(entry.get("record"), dict)
               and entry["record"].get("asset") == asset_ref]
    if len(matches) != 1:
        raise ValueError("E8_C05_SOURCE_ASSET_NOT_UNIQUE")
    entry = matches[0]
    if set(entry) != {"record", "pins"} or entry["pins"]:
        raise ValueError("E8_C05_SOURCE_ASSET_HAS_PINS")
    return entry


def _read_and_optionally_import(
    source: VolumeAssetStore,
    archive: VolumeAssetStore,
    source_principal: dict[str, Any],
    archive_principal: dict[str, Any],
    entry: dict[str, Any],
    *,
    checkpoint_id: str,
    operation_id: str,
) -> str:
    record = entry["record"]
    ref = record["asset"]
    started = archive.import_begin(archive_principal, {
        "checkpoint_id": checkpoint_id,
        "manifest_sha256": hashlib.sha256(_canonical([entry])).hexdigest(),
        "operation_id": operation_id,
        "entry": entry,
    })
    if started.get("state") == "finalized":
        if started.get("record") != record:
            raise ValueError("E8_C05_ARCHIVE_RECORD_MISMATCH")
        return "already_finalized"
    upload = started.get("upload")
    if not isinstance(upload, dict) or not isinstance(upload.get("upload_id"), str):
        raise ValueError("E8_C05_IMPORT_STATE_INVALID")

    offset = 0
    digest = hashlib.sha256()
    total_bytes = 0
    chunk_limit = min(source.chunk_limit, archive.chunk_limit, _CHUNK)
    while offset < record["byte_length"]:
        chunk = source.read_chunk(source_principal, {
            "asset": ref, "offset": offset, "max_bytes": chunk_limit,
        })
        try:
            content = base64.b64decode(chunk["data_base64"], validate=True)
        except (KeyError, ValueError, TypeError):
            raise ValueError("E8_C05_SOURCE_CHUNK_INVALID") from None
        if (chunk.get("asset") != ref or chunk.get("offset") != offset
                or chunk.get("byte_length") != len(content) or not content
                or chunk.get("sha256") != hashlib.sha256(content).hexdigest()
                or chunk.get("total_bytes") != record["byte_length"]):
            raise ValueError("E8_C05_SOURCE_CHUNK_INVALID")
        digest.update(content)
        total_bytes += len(content)
        archive.write_chunk(archive_principal, {
            "upload_id": upload["upload_id"], "offset": offset,
            "byte_length": len(content), "sha256": hashlib.sha256(content).hexdigest(),
            "data_base64": base64.b64encode(content).decode("ascii"),
        })
        offset += len(content)
    if total_bytes != record["byte_length"] or digest.hexdigest() != ref["sha256"]:
        raise ValueError("E8_C05_SOURCE_CONTENT_HASH_MISMATCH")
    finalized = archive.finalize(archive_principal, {
        "upload_id": upload["upload_id"], "operation_id": operation_id,
    })
    if finalized != record:
        raise ValueError("E8_C05_ARCHIVE_RECORD_MISMATCH")
    return "imported"


def _verify_bytes(store: VolumeAssetStore, principal: dict[str, Any], record: dict[str, Any]) -> str:
    ref = record["asset"]
    digest = hashlib.sha256()
    offset = 0
    total = 0
    while offset < record["byte_length"]:
        chunk = store.read_chunk(principal, {
            "asset": ref, "offset": offset, "max_bytes": min(store.chunk_limit, _CHUNK),
        })
        try:
            content = base64.b64decode(chunk["data_base64"], validate=True)
        except (KeyError, ValueError, TypeError):
            raise ValueError("E8_C05_READBACK_CHUNK_INVALID") from None
        if (chunk.get("offset") != offset or not content
                or chunk.get("byte_length") != len(content)
                or chunk.get("sha256") != hashlib.sha256(content).hexdigest()
                or chunk.get("total_bytes") != record["byte_length"]):
            raise ValueError("E8_C05_READBACK_CHUNK_INVALID")
        digest.update(content)
        total += len(content)
        offset += len(content)
    if total != record["byte_length"] or digest.hexdigest() != ref["sha256"]:
        raise ValueError("E8_C05_READBACK_HASH_MISMATCH")
    return digest.hexdigest()


def fingerprint_c05_checkpoint_pin(
    store: VolumeAssetStore,
    principal: dict[str, Any],
    *,
    pin_request: dict[str, Any],
    public_key: Ed25519PublicKey,
    key_id: str,
) -> str:
    """Prove that a volume restore retained existing C05 bytes and the original signed pin."""
    def forbid_signing(_payload):
        raise ValueError("A restore probe must never mint or repair a pin.")

    try:
        receipt = store.pin(principal, pin_request, signer=forbid_signing, key_id=key_id)
    except AssetError as exc:
        if exc.code != "PIN_SIGNING_FAILED":
            raise
        raise ValueError("E8_C05_CHECKPOINT_PIN_MISSING") from None
    fields = {"pin", "issuer", "key_id", "pinned_at", "signature"}
    if (set(receipt) != fields or receipt["pin"] != pin_request or receipt["issuer"] != "artifact-store"
            or receipt["key_id"] != key_id):
        raise ValueError("E8_C05_CHECKPOINT_PIN_INVALID")
    signed = {name: value for name, value in receipt.items() if name != "signature"}
    try:
        signature = receipt["signature"]
        decoded = base64.b64decode(signature + "=" * (-len(signature) % 4), altchars=b"-_", validate=True)
        public_key.verify(decoded, _canonical(signed))
    except (InvalidSignature, TypeError, ValueError):
        raise ValueError("E8_C05_CHECKPOINT_PIN_INVALID") from None
    record = store.head(principal, {"asset": pin_request["asset"]})
    content_sha = _verify_bytes(store, principal, record)
    return hashlib.sha256(_canonical({"record": record, "pin_receipt": receipt, "content_sha256": content_sha})).hexdigest()


def build_c05_archive_restore_proof(
    *,
    source_store: VolumeAssetStore,
    archive_store: VolumeAssetStore,
    source_principal: dict[str, Any],
    archive_principal: dict[str, Any],
    policy: dict[str, Any],
    retention_record: dict[str, Any],
    asset_ref: dict[str, Any],
    source_volume_id: str,
    archive_volume_id: str,
    operation_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Copy one exact dry-run candidate through C05 import and verify its restore.

    Source and archive stores must live on different devices. This synthetic E8
    proof does not remove hot data, call the purge route, or authorize retention.
    """
    policy = validate_storage_policy(policy)
    if policy["synthetic_only"] is not True:
        raise ValueError("E8_C05_SYNTHETIC_POLICY_REQUIRED")
    if (not isinstance(operation_id, str) or not _ID.fullmatch(operation_id)
            or not isinstance(source_volume_id, str) or not _ID.fullmatch(source_volume_id)
            or not isinstance(archive_volume_id, str) or not _ID.fullmatch(archive_volume_id)
            or source_volume_id == archive_volume_id):
        raise ValueError("E8_C05_ARCHIVE_IDENTITY_INVALID")
    policy_volume_ids = {volume["volume_id"] for volume in policy["volumes"]}
    if source_volume_id not in policy_volume_ids or archive_volume_id not in policy_volume_ids:
        raise ValueError("E8_C05_ARCHIVE_VOLUME_NOT_IN_POLICY")
    if _filesystem_device(source_store.root) == _filesystem_device(archive_store.root):
        raise ValueError("E8_C05_ARCHIVE_VOLUME_NOT_SEPARATE")
    if (not isinstance(asset_ref, dict) or set(asset_ref) != {"asset_id", "revision", "sha256"}
            or not isinstance(asset_ref.get("asset_id"), str) or not _ID.fullmatch(asset_ref["asset_id"])
            or type(asset_ref.get("revision")) is not int or asset_ref["revision"] < 1
            or not isinstance(asset_ref.get("sha256"), str) or not _SHA256.fullmatch(asset_ref["sha256"])):
        raise ValueError("E8_C05_ASSET_REF_INVALID")
    retention_plan = plan_retention([retention_record], policy, now=now)
    candidate = retention_plan["items"][0]
    if (candidate["action"] != "archive_candidate" or candidate["reason"] != "DRY_RUN_ONLY"
            or retention_record.get("resource_id") != asset_ref["asset_id"]
            or retention_record.get("asset_revision") != asset_ref["revision"]
            or retention_record.get("sha256") != asset_ref["sha256"]):
        raise ValueError("E8_C05_RETENTION_CANDIDATE_REQUIRED")

    operation_hash = hashlib.sha256(operation_id.encode("utf-8")).hexdigest()[:32]
    source_checkpoint_id = "e8src-" + operation_hash
    archive_checkpoint_id = "e8imp-" + operation_hash
    import_operation_id = "e8copy-" + operation_hash
    readback_checkpoint_id = "e8read-" + operation_hash
    source_entries, source_manifest_sha256, source_total = _pages(
        source_store, source_principal, source_checkpoint_id,
    )
    entry = _find_entry(source_entries, asset_ref)
    record = entry["record"]
    if (record["byte_length"] != retention_record["bytes"]
            or record["asset"]["sha256"] != retention_record["sha256"]):
        raise ValueError("E8_C05_RETENTION_SOURCE_BINDING_MISMATCH")
    transfer_manifest_sha256 = hashlib.sha256(_canonical([entry])).hexdigest()
    try:
        _read_and_optionally_import(
            source_store, archive_store, source_principal, archive_principal, entry,
            checkpoint_id=archive_checkpoint_id, operation_id=import_operation_id,
        )
        seal = archive_store.import_seal(archive_principal, {
            "checkpoint_id": archive_checkpoint_id,
            "manifest_sha256": transfer_manifest_sha256,
            "total_revisions": 1,
            "operation_id": "e8seal-" + operation_hash,
        })
    except AssetError as exc:
        if exc.code != "INPUT_CONFLICT":
            raise
        # A lost response after an earlier successful seal is resolved only by
        # the C05 sealed receipt with the same immutable package identity.
        seal = archive_store.import_seal(archive_principal, {
            "checkpoint_id": archive_checkpoint_id,
            "manifest_sha256": transfer_manifest_sha256,
            "total_revisions": 1,
            "operation_id": "e8seal-" + operation_hash,
        })
    if (seal.get("state") != "verified" or seal.get("manifest_sha256") != transfer_manifest_sha256
            or seal.get("total_revisions") != 1):
        raise ValueError("E8_C05_ARCHIVE_SEAL_MISMATCH")

    archive_entries, archive_manifest_sha256, archive_total = _pages(
        archive_store, archive_principal, readback_checkpoint_id,
    )
    readback_entry = _find_entry(archive_entries, asset_ref)
    if readback_entry != entry or archive_total < 1:
        raise ValueError("E8_C05_ARCHIVE_MANIFEST_READBACK_MISMATCH")
    readback_sha256 = _verify_bytes(archive_store, archive_principal, record)
    source_sha256 = _verify_bytes(source_store, source_principal, record)
    if source_sha256 != readback_sha256 or readback_sha256 != asset_ref["sha256"]:
        raise ValueError("E8_C05_ARCHIVE_CONTENT_READBACK_MISMATCH")
    if archive_store.verify_import_checkpoint(
        archive_principal, checkpoint_id=archive_checkpoint_id,
        manifest_sha256=transfer_manifest_sha256, total_revisions=1,
    ) != seal:
        raise ValueError("E8_C05_ARCHIVE_SEAL_MISMATCH")

    proof = {
        "schema": "c05-archive-restore-proof-v1",
        "instance_id": retention_record["instance_id"],
        "profile": retention_record["profile"],
        "policy_id": policy["policy_id"],
        "policy_revision": policy["revision"],
        "operation_id": operation_id,
        "resource_id": retention_record["resource_id"],
        "asset": asset_ref,
        "byte_length": record["byte_length"],
        "source_volume_id": source_volume_id,
        "archive_volume_id": archive_volume_id,
        "archive_ref": archive_checkpoint_id,
        "source_checkpoint_id": source_checkpoint_id,
        "source_manifest_sha256": source_manifest_sha256,
        "source_manifest_count": source_total,
        "archive_checkpoint_id": archive_checkpoint_id,
        "archive_manifest_sha256": transfer_manifest_sha256,
        "archive_seal_state": seal["state"],
        "archive_readback_checkpoint_id": readback_checkpoint_id,
        "archive_readback_manifest_sha256": archive_manifest_sha256,
        "archive_readback_count": archive_total,
        "source_content_sha256": source_sha256,
        "archive_content_sha256": readback_sha256,
        "package_state": "verified",
        "source_preserved": True,
        "source_purge_invoked": False,
        "verified": True,
    }
    proof["proof_sha256"] = hashlib.sha256(_canonical(proof)).hexdigest()
    return proof


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True,
                        help="private synthetic JSON with policy, record, asset ref and operation identity")
    parser.add_argument("--fixture-root", type=Path, required=True,
                        help="marked disposable root containing this instance's source/archive stores")
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--archive-root", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if (_is_link_or_junction(args.input) or not args.input.is_file()
                or args.input.stat().st_size > 2 * 1024 * 1024):
            raise ValueError("E8_C05_INPUT_INVALID")
        value = json.loads(args.input.read_text(encoding="utf-8"))
        required = {"instance_id", "policy", "retention_record", "asset_ref", "source_volume_id",
                    "archive_volume_id", "operation_id"}
        if (not isinstance(value, dict) or set(value) != required
                or not isinstance(value.get("instance_id"), str)):
            raise ValueError("E8_C05_INPUT_INVALID")
        _require_fixture_markers(args.fixture_root, value["instance_id"],
                                 args.source_root, args.archive_root)
        source = VolumeAssetStore(args.source_root)
        archive = VolumeAssetStore(args.archive_root)
        source_principal = {"subject": "e8-storage-source-reader",
                            "read_scopes": ["source", "maintenance"],
                            "write_scopes": []}
        archive_principal = {"subject": "e8-storage-archive-writer",
                             "read_scopes": ["source", "maintenance"],
                             "write_scopes": ["source", "maintenance"]}
        proof = build_c05_archive_restore_proof(
            source_store=source, archive_store=archive,
            source_principal=source_principal, archive_principal=archive_principal,
            policy=value["policy"], retention_record=value["retention_record"],
            asset_ref=value["asset_ref"], source_volume_id=value["source_volume_id"],
            archive_volume_id=value["archive_volume_id"], operation_id=value["operation_id"],
        )
        print(json.dumps(proof, sort_keys=True, separators=(",", ":")))
        return 0
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        code = str(exc) if str(exc).startswith("E8_C05_") else "E8_C05_ARCHIVE_PROOF_FAILED"
        print(json.dumps({"verified": False, "code": code}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
