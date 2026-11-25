"""Check the platform v1 JSON Schema and its canonical digest manifest."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator


ROOT = Path(__file__).parent
EXPECTED = {
    "ContentItem/v1": "content_item",
    "SourceObservation/v1": "source_observation",
    "Job/v1": "job",
    "QualityEvidence/v1": "quality_evidence",
    "MediaAsset/v1": "media_asset",
    "PublicationSnapshot/v1": "publication_snapshot",
    "DeliveryReceipt/v1": "delivery_receipt",
    "RecoveryReceipt/v1": "recovery_receipt",
}


def canonical_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def check() -> dict:
    schema = json.loads((ROOT / "schemas.json").read_text(encoding="utf-8"))
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    if manifest.get("contract_version") != "1":
        raise ValueError("CONTRACT_VERSION_MISMATCH")
    if set(schema["$defs"]) < set(EXPECTED.values()):
        raise ValueError("CONTRACT_SCHEMA_MISSING")
    if manifest.get("contracts") != sorted(EXPECTED):
        raise ValueError("CONTRACT_MANIFEST_MISMATCH")
    digest = hashlib.sha256(canonical_bytes(schema)).hexdigest()
    if manifest.get("schema_sha256_canonical") != digest:
        raise ValueError("CONTRACT_DIGEST_MISMATCH")
    return {"contract_version": "1", "contracts": len(EXPECTED),
            "schema_sha256": f"sha256:{digest}"}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
