"""C05 S06 bridge for verified MAX media and durable delivery evidence."""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from recept_asset_store import ReceptAssetStore


_CHUNK_BYTES = 262_144
_MAX_EVIDENCE_BYTES = 128 * 1024


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


class C05BrowserAssets:
    """Read pinned media and persist/pin bounded receipts through S06 only."""

    def __init__(self, store: ReceptAssetStore, *, principal: dict[str, Any],
                 max_image_bytes: int = 32 * 1024 * 1024):
        self.store = store
        self.principal = principal
        self.max_image_bytes = max_image_bytes

    def read_image(self, asset: dict[str, Any]) -> tuple[bytes, str]:
        record = self.store.head(self.principal, {"asset": asset})
        if (not isinstance(record, dict) or record.get("integrity") != "verified"
                or record.get("asset") != asset):
            raise ValueError("S23_IMAGE_ASSET_HEAD_INVALID")
        total = record.get("byte_length")
        media_type = record.get("media_type")
        if (type(total) is not int or not 0 < total <= self.max_image_bytes
                or media_type not in {"image/jpeg", "image/png"}):
            raise ValueError("S23_IMAGE_ASSET_METADATA_INVALID")

        offset = 0
        chunks: list[bytes] = []
        while offset < total:
            result = self.store.read_chunk(
                self.principal,
                {"asset": asset, "offset": offset,
                 "max_bytes": min(_CHUNK_BYTES, total - offset)},
            )
            try:
                raw = base64.b64decode(result["data_base64"], validate=True)
            except (KeyError, TypeError, ValueError):
                raise ValueError("S23_IMAGE_CHUNK_INVALID") from None
            length = len(raw)
            if (result.get("asset") != asset or result.get("offset") != offset
                    or result.get("total_bytes") != total
                    or result.get("byte_length") != length or length == 0
                    or result.get("sha256") != hashlib.sha256(raw).hexdigest()
                    or result.get("eof") is not (offset + length >= total)
                    or offset + length > total):
                raise ValueError("S23_IMAGE_CHUNK_INVALID")
            chunks.append(raw)
            offset += length
        content = b"".join(chunks)
        if (len(content) != total
                or hashlib.sha256(content).hexdigest() != asset.get("sha256")):
            raise ValueError("S23_IMAGE_ASSET_HASH_MISMATCH")
        return content, media_type

    def write_evidence(self, document: dict[str, Any]):
        raw = _canonical(document)
        if not raw or len(raw) > _MAX_EVIDENCE_BYTES:
            raise ValueError("S23_DELIVERY_EVIDENCE_TOO_LARGE")
        digest = hashlib.sha256(raw).hexdigest()
        effect = document.get("effect")
        effect_id = effect.get("effect_id") if isinstance(effect, dict) else None
        if not isinstance(effect_id, str) or not effect_id:
            raise ValueError("S23_DELIVERY_EVIDENCE_EFFECT_INVALID")
        stable = hashlib.sha256(effect_id.encode("utf-8")).hexdigest()
        operation_id = "s23-evidence-" + stable[:40]
        trace_id = "s23-trace-" + stable[:32]
        metadata = {"kind": "delivery_evidence", "scope": "publishing",
                    "privacy": "restricted", "rights_evidence": []}
        started = self.store.begin(self.principal, {
            "mode": "create", "operation_id": operation_id, "trace_id": trace_id,
            "spec": {"byte_length": len(raw), "media_type": "text/plain",
                     "sha256": digest, "metadata": metadata},
        })
        if not isinstance(started, dict):
            raise ValueError("S23_DELIVERY_EVIDENCE_BEGIN_INVALID")
        if started.get("state") == "finalized":
            record = started.get("record")
        elif started.get("state") == "upload":
            upload = started.get("upload")
            if (not isinstance(upload, dict) or not isinstance(upload.get("upload_id"), str)
                    or not isinstance(upload.get("chunk_limit"), int)
                    or upload["chunk_limit"] < 1):
                raise ValueError("S23_DELIVERY_EVIDENCE_UPLOAD_INVALID")
            offset = upload.get("next_offset", 0)
            if type(offset) is not int or not 0 <= offset <= len(raw):
                raise ValueError("S23_DELIVERY_EVIDENCE_UPLOAD_INVALID")
            limit = min(upload["chunk_limit"], _CHUNK_BYTES)
            while offset < len(raw):
                chunk = raw[offset:offset + limit]
                result = self.store.write_chunk(self.principal, {
                    "upload_id": upload["upload_id"], "offset": offset,
                    "byte_length": len(chunk), "sha256": hashlib.sha256(chunk).hexdigest(),
                    "data_base64": base64.b64encode(chunk).decode("ascii"),
                })
                if not isinstance(result, dict) or result.get("next_offset") != offset + len(chunk):
                    raise ValueError("S23_DELIVERY_EVIDENCE_CHUNK_INVALID")
                offset += len(chunk)
            record = self.store.finalize(self.principal, {
                "upload_id": upload["upload_id"], "operation_id": operation_id,
            })
        else:
            raise ValueError("S23_DELIVERY_EVIDENCE_BEGIN_INVALID")

        asset = self._asset_ref(record, digest, len(raw))
        pin = self.store.pin(self.principal, {
            "asset": asset, "reference_id": "s23-evidence-" + stable[:40],
            "scope": "publishing",
        }, signer=lambda _payload: b"", key_id="s06-managed")
        if (not isinstance(pin, dict) or pin.get("pin", {}).get("asset") != asset
                or pin.get("pin", {}).get("scope") != "publishing"
                or pin.get("issuer") != "artifact-store"
                or not isinstance(pin.get("key_id"), str) or not pin["key_id"]
                or not isinstance(pin.get("signature"), str) or not pin["signature"]):
            raise ValueError("S23_DELIVERY_EVIDENCE_PIN_INVALID")
        return asset, pin

    @staticmethod
    def _asset_ref(record: Any, digest: str, byte_length: int) -> dict[str, Any]:
        if not isinstance(record, dict) or record.get("integrity") != "verified":
            raise ValueError("S23_DELIVERY_EVIDENCE_RECORD_INVALID")
        asset = record.get("asset")
        if (not isinstance(asset, dict) or not isinstance(asset.get("asset_id"), str)
                or not asset["asset_id"] or type(asset.get("revision")) is not int
                or asset["revision"] < 1 or asset.get("sha256") != digest
                or record.get("byte_length") != byte_length
                or not isinstance(record.get("receipt_id"), str)
                or not record["receipt_id"]):
            raise ValueError("S23_DELIVERY_EVIDENCE_RECORD_INVALID")
        return {"asset_id": asset["asset_id"], "revision": asset["revision"],
                "sha256": digest}
