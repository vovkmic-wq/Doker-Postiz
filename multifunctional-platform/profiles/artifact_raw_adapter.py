"""Adapt the C05 volume store to NEWS raw-capture receipts."""

from __future__ import annotations

import base64
import hashlib
from typing import Any

from artifact_store import AssetError, VolumeAssetStore, _sniff


class C05RawAssetAdapter:
    """Persist source response bytes through the same immutable C05 API as peers."""

    def __init__(self, store: VolumeAssetStore, *, principal: dict[str, Any]):
        self.store = store
        self.principal = principal

    def put(self, content: bytes, *, expected_sha256: str) -> dict[str, Any]:
        if not isinstance(content, bytes):
            raise ValueError("RAW_CONTENT_MUST_BE_BYTES")
        digest = hashlib.sha256(content).hexdigest()
        if digest != expected_sha256:
            raise ValueError("RAW_HASH_MISMATCH")
        media_type = _sniff(content[:8192])
        operation_id = "raw-" + digest[:48]
        request = {
            "mode": "create",
            "operation_id": operation_id,
            "trace_id": "source-raw-" + digest[:32],
            "spec": {
                "byte_length": len(content),
                "media_type": media_type,
                "sha256": digest,
                "metadata": {
                    "kind": "source_original",
                    "scope": "source",
                    "privacy": "internal",
                    "rights_evidence": [],
                },
            },
        }
        try:
            started = self.store.begin(self.principal, request)
        except AssetError as error:
            # У старых текстовых RSS граница пробы могла пройти внутри символа.
            # Повторно сверяем всю спецификацию только для завершённой операции.
            if (error.code != "INPUT_CONFLICT" or media_type != "application/octet-stream"
                    or len(content) <= 8192 or b"\x00" in content):
                raise
            try:
                content.decode("utf-8")
            except UnicodeDecodeError:
                raise error from None
            prior = self.store.inspect_upload(self.principal, operation_id)
            if prior["state"] != "finalized":
                raise
            legacy = {**request, "spec": {**request["spec"], "media_type": "text/plain"}}
            started = self.store.begin(self.principal, legacy)
            if started != prior:
                raise
        if started["state"] == "finalized":
            return self._verified_receipt(started["record"], digest, len(content))
        upload = started["upload"]
        try:
            offset = upload["next_offset"]
            while offset < len(content):
                chunk = content[offset : offset + upload["chunk_limit"]]
                response = self.store.write_chunk(
                    self.principal,
                    {
                        "upload_id": upload["upload_id"],
                        "offset": offset,
                        "byte_length": len(chunk),
                        "sha256": hashlib.sha256(chunk).hexdigest(),
                        "data_base64": base64.b64encode(chunk).decode("ascii"),
                    },
                )
                if response["next_offset"] != offset + len(chunk):
                    raise ValueError("RAW_CHUNK_RECEIPT_INVALID")
                offset = response["next_offset"]
            record = self.store.finalize(
                self.principal,
                {"upload_id": upload["upload_id"], "operation_id": operation_id},
            )
        except AssetError as error:
            if error.code != "ACCESS_DENIED":
                raise
            # Another worker can finish this exact content-addressed upload
            # after our begin() and before write_chunk(). Reconcile by the
            # same owner/operation/spec; never treat an unfinished upload as success.
            current = self.store.begin(self.principal, request)
            if current.get("state") != "finalized":
                raise
            record = current.get("record")
        return self._verified_receipt(record, digest, len(content))

    def _verified_receipt(self, record: dict[str, Any], digest: str, size: int) -> dict[str, Any]:
        self._verify_record(record, digest, size)
        if self.store.verify_asset(self.principal, record["asset"]) != record:
            raise ValueError("RAW_STORE_RECEIPT_INVALID")
        return self._receipt(record)

    @staticmethod
    def _verify_record(record: dict[str, Any], digest: str, size: int) -> None:
        if not isinstance(record, dict):
            raise ValueError("RAW_STORE_RECEIPT_INVALID")
        asset = record.get("asset", {})
        if (
            record.get("integrity") != "verified"
            or asset.get("sha256") != digest
            or record.get("byte_length") != size
            or not asset.get("asset_id")
            or not isinstance(asset.get("revision"), int)
            or not record.get("receipt_id")
        ):
            raise ValueError("RAW_STORE_RECEIPT_INVALID")

    @staticmethod
    def _receipt(record: dict[str, Any]) -> dict[str, Any]:
        return {
            "asset_id": record["asset"]["asset_id"],
            "revision": record["asset"]["revision"],
            "sha256": record["asset"]["sha256"],
            "size_bytes": record["byte_length"],
            "receipt_id": record["receipt_id"],
        }
