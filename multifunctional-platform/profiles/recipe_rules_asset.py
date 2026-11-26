"""Persist the pinned C07 rules bundle through the existing C05 asset store."""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from artifact_store import VolumeAssetStore

import recipe_normalizer
from recipe_task_contract import validate_c07_result, validate_c07_task


class C05RecipeRulesAdapter:
    """Create or reuse one immutable preparation-scoped rules asset."""

    def __init__(
        self,
        store: VolumeAssetStore,
        *,
        principal: dict[str, Any],
        signer: Callable[[bytes], bytes],
        verifier: Callable[[bytes, bytes], None],
        key_id: str,
    ):
        self.store = store
        self.principal = principal
        self.signer = signer
        self.verifier = verifier
        self.key_id = key_id

    def normalize(self, request: dict[str, Any]) -> dict[str, Any]:
        """Persist registry evidence, then call the pure C07 compute function."""
        validate_c07_task(request)
        rules = request.get("rules") if isinstance(request, dict) else None
        unit_rules = rules.get("unit_standard") if isinstance(rules, dict) else None
        version = unit_rules.get("version") if isinstance(unit_rules, dict) else None
        if not isinstance(version, str):
            raise ValueError("RULES_VERSION_REQUIRED")
        evidence = self.ensure_rules_asset(version)
        result = recipe_normalizer.normalize_recipe(request, conversion_evidence=evidence)
        return validate_c07_result(result)

    def normalize_and_persist(self, request: dict[str, Any]) -> dict[str, Any]:
        """Compute C07 and persist its exact result as an idempotent C05 asset.

        The operation ID is derived from the complete canonical input, so an
        identical replay can only recover the same immutable result asset.
        This does not commit a C03 recipe revision or complete a C04 job.
        """
        result = self.normalize(request)
        input_sha = hashlib.sha256(recipe_normalizer._canonical(request)).hexdigest()
        implementation_sha = hashlib.sha256(
            Path(recipe_normalizer.__file__).read_bytes()
        ).hexdigest()
        adapter_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        raw = recipe_normalizer._canonical(result["conversion_map"]) + b"\n"
        digest = hashlib.sha256(raw).hexdigest()
        operation_identity = hashlib.sha256(
            recipe_normalizer._canonical(
                {
                    "input_sha256": input_sha,
                    "normalizer_sha256": implementation_sha,
                    "adapter_sha256": adapter_sha,
                }
            )
        ).hexdigest()
        operation_id = "recipe-normalize-" + operation_identity[:40]
        trace_id = "recipe-normalize-sha256-" + operation_identity[:32]
        begin = self.store.begin(
            self.principal,
            {
                "mode": "create",
                "operation_id": operation_id,
                "trace_id": trace_id,
                "spec": {
                    "byte_length": len(raw),
                    "media_type": "text/plain",
                    "sha256": digest,
                    "metadata": {
                        "kind": "conversion_map",
                        "scope": "preparation",
                        "privacy": "internal",
                        "rights_evidence": [request["original_asset"]],
                    },
                },
            },
        )
        if begin.get("state") == "finalized":
            asset = self._receipt(begin.get("record"), digest, len(raw))
            self._pin_asset(asset, "recipe-normalization-result-" + operation_identity)
            return {
                "result": result,
                "asset": asset,
                "input_sha256": input_sha,
                "normalizer_sha256": implementation_sha,
                "adapter_sha256": adapter_sha,
            }

        upload = begin.get("upload")
        if not isinstance(upload, dict):
            raise ValueError("NORMALIZATION_ASSET_UPLOAD_INVALID")
        offset = upload.get("next_offset")
        chunk_limit = upload.get("chunk_limit")
        upload_id = upload.get("upload_id")
        if (
            not isinstance(offset, int)
            or isinstance(offset, bool)
            or not 0 <= offset <= len(raw)
            or not isinstance(chunk_limit, int)
            or isinstance(chunk_limit, bool)
            or chunk_limit < 1
            or not isinstance(upload_id, str)
            or not upload_id
        ):
            raise ValueError("NORMALIZATION_ASSET_UPLOAD_INVALID")
        while offset < len(raw):
            chunk = raw[offset : offset + chunk_limit]
            receipt = self.store.write_chunk(
                self.principal,
                {
                    "upload_id": upload_id,
                    "offset": offset,
                    "byte_length": len(chunk),
                    "sha256": hashlib.sha256(chunk).hexdigest(),
                    "data_base64": base64.b64encode(chunk).decode("ascii"),
                },
            )
            next_offset = receipt.get("next_offset")
            if (
                not isinstance(next_offset, int)
                or isinstance(next_offset, bool)
                or next_offset != offset + len(chunk)
            ):
                raise ValueError("NORMALIZATION_ASSET_CHUNK_RECEIPT_INVALID")
            offset = next_offset
        record = self.store.finalize(
            self.principal,
            {"upload_id": upload_id, "operation_id": operation_id},
        )
        asset = self._receipt(record, digest, len(raw))
        self._pin_asset(asset, "recipe-normalization-result-" + operation_identity)
        return {
            "result": result,
            "asset": asset,
            "input_sha256": input_sha,
            "normalizer_sha256": implementation_sha,
            "adapter_sha256": adapter_sha,
        }

    def ensure_rules_asset(
        self, version: str = recipe_normalizer.RULES_DEFAULT_VERSION
    ) -> dict[str, Any]:
        path = recipe_normalizer.rules_path_for(version)
        expected_digest = recipe_normalizer.rules_sha256_for(version)
        raw = path.read_bytes()
        _, expected_sha, _, _ = recipe_normalizer._load_rules(version)
        digest = hashlib.sha256(raw).hexdigest()
        if digest != expected_sha or digest != expected_digest:
            raise ValueError("RULES_BUNDLE_HASH_MISMATCH")

        operation_id = "recipe-rules-" + digest[:40]
        request = {
            "mode": "create",
            "operation_id": operation_id,
            "trace_id": "recipe-rules-sha256-" + digest[:32],
            "spec": {
                "byte_length": len(raw),
                "media_type": "text/plain",
                "sha256": digest,
                "metadata": {
                    "kind": "policy_definition",
                    "scope": "preparation",
                    "privacy": "internal",
                    "rights_evidence": [],
                },
            },
        }
        started = self.store.begin(self.principal, request)
        if started.get("state") == "finalized":
            asset = self._receipt(started.get("record"), digest, len(raw))
            self._pin(asset)
            return asset

        upload = started.get("upload")
        if not isinstance(upload, dict):
            raise ValueError("RULES_ASSET_UPLOAD_INVALID")
        offset = upload.get("next_offset")
        chunk_limit = upload.get("chunk_limit")
        if (
            not isinstance(offset, int)
            or isinstance(offset, bool)
            or not 0 <= offset <= len(raw)
            or not isinstance(chunk_limit, int)
            or isinstance(chunk_limit, bool)
            or chunk_limit < 1
            or not isinstance(upload.get("upload_id"), str)
            or not upload["upload_id"]
        ):
            raise ValueError("RULES_ASSET_UPLOAD_INVALID")
        while offset < len(raw):
            chunk = raw[offset : offset + chunk_limit]
            result = self.store.write_chunk(
                self.principal,
                {
                    "upload_id": upload.get("upload_id"),
                    "offset": offset,
                    "byte_length": len(chunk),
                    "sha256": hashlib.sha256(chunk).hexdigest(),
                    "data_base64": base64.b64encode(chunk).decode("ascii"),
                },
            )
            next_offset = result.get("next_offset")
            if (
                not isinstance(next_offset, int)
                or isinstance(next_offset, bool)
                or next_offset != offset + len(chunk)
            ):
                raise ValueError("RULES_ASSET_CHUNK_RECEIPT_INVALID")
            offset = next_offset
        record = self.store.finalize(
            self.principal,
            {"upload_id": upload.get("upload_id"), "operation_id": operation_id},
        )
        asset = self._receipt(record, digest, len(raw))
        self._pin(asset)
        return asset

    def _pin(self, asset: dict[str, Any]) -> None:
        self._pin_asset(asset, self._pin_reference_id(asset["sha256"]))

    def _pin_asset(self, asset: dict[str, Any], reference_id: str) -> None:
        request = {
            "asset": asset,
            "reference_id": reference_id,
            "scope": "preparation",
        }
        pin = self.store.pin(self.principal, request, signer=self.signer, key_id=self.key_id)
        if (
            not isinstance(pin, dict)
            or pin.get("pin") != request
            or pin.get("issuer") != "artifact-store"
            or pin.get("key_id") != self.key_id
            or not isinstance(pin.get("signature"), str)
            or not pin["signature"]
        ):
            raise ValueError("RULES_ASSET_PIN_INVALID")
        unsigned = {key: value for key, value in pin.items() if key != "signature"}
        try:
            signature = pin["signature"]
            signature_bytes = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
            payload = json.dumps(
                unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            self.verifier(signature_bytes, payload)
        except Exception:
            raise ValueError("RULES_ASSET_PIN_SIGNATURE_INVALID") from None

    @staticmethod
    def _pin_reference_id(digest: str) -> str:
        if digest == recipe_normalizer.RULES_BUNDLE_SHA256:
            return "recipe-normalizer-rules-v1"
        if digest == recipe_normalizer.RULES_V2_BUNDLE_SHA256:
            return "recipe-normalizer-rules-v2"
        raise ValueError("RULES_BUNDLE_HASH_MISMATCH")

    @staticmethod
    def _receipt(record: Any, digest: str, size: int) -> dict[str, Any]:
        if not isinstance(record, dict):
            raise ValueError("RULES_ASSET_RECEIPT_INVALID")
        asset = record.get("asset")
        if (
            record.get("integrity") != "verified"
            or record.get("byte_length") != size
            or not isinstance(asset, dict)
            or asset.get("sha256") != digest
            or not isinstance(asset.get("asset_id"), str)
            or not asset["asset_id"]
            or not isinstance(asset.get("revision"), int)
            or isinstance(asset.get("revision"), bool)
            or asset["revision"] < 1
            or not isinstance(record.get("receipt_id"), str)
            or not record["receipt_id"]
        ):
            raise ValueError("RULES_ASSET_RECEIPT_INVALID")
        return {
            "asset_id": asset["asset_id"],
            "revision": asset["revision"],
            "sha256": digest,
        }
