"""Deterministically convert the supplied SPb/LO catalog to inert candidates.

This module performs local JSON parsing and hashing only. It has no HTTP client
and never activates, admits, or polls a source.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "565_istochnikov_SPb_LO_2026-12-06.json"
OUTPUT = ROOT / "565_candidates.disabled.json"
PROVENANCE = ROOT / "catalog-provenance.json"
APPROVED_INPUT_SHA256 = "07024a88637b469cdbe2454a05e56ff6c21648e6d4c48cade810786d41349fb4"
URL_FIELDS = {
    "website": "website_page",
    "rss": "rss_atom_candidate",
    "primary_url": "primary_reference",
    "forum": "forum_reference",
    "vk": "vk_channel_or_page",
    "telegram": "telegram_channel",
    "max": "max_channel",
    "alternate_vk": "vk_alternate",
    "alternate_max": "max_alternate",
    "regional_pages": "regional_page_reference_only",
    "rss_evidence_url": "rss_evidence_reference",
    "source_homepage": "website_page_reference",
}
FALSE_POLICY = {
    "source_enabled": False,
    "admitted": False,
    "polling_authorized": False,
    "rights_verified": False,
    "collection_permitted": False,
    "translation_permitted": False,
    "external_publication_permitted": False,
    "media_permitted": False,
}


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _row_bytes(row: dict[str, Any]) -> bytes:
    return json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject duplicate members at every nesting depth during JSON parsing."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("CATALOG_DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def _endpoint(field: str, url: str, *, index: int | None = None) -> dict[str, Any]:
    parts = urlsplit(url)
    # This records syntax only. Even HTTPS is not runtime-approved.
    scheme = parts.scheme.lower()
    endpoint = {
        "field": field,
        "type": URL_FIELDS[field],
        "url": url,
        "scheme": scheme,
        "https_syntax_only": scheme == "https",
        "runtime_eligible": False,
        "runtime_ineligibility": "not_reviewed_or_admitted",
        "non_https_http_endpoint": scheme in {"http", "https"} and scheme != "https",
    }
    if index is not None:
        endpoint["index"] = index
    if field == "regional_pages":
        endpoint["runtime_ineligibility"] = "regional_reference_only_no_source_admission"
    return endpoint


def build_artifacts(input_path: Path = INPUT) -> tuple[bytes, bytes]:
    raw = input_path.read_bytes()
    source_sha = hashlib.sha256(raw).hexdigest()
    if source_sha != APPROVED_INPUT_SHA256:
        raise ValueError("CATALOG_DIGEST_UNAPPROVED")
    rows = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_json_object)
    if not isinstance(rows, list) or len(rows) != 565:
        raise ValueError("CATALOG_EXPECTED_565_ROWS")

    candidates: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or type(row.get("id")) is not int:
            raise ValueError("CATALOG_ROW_INVALID")
        for field in URL_FIELDS:
            if field not in row or row[field] is None:
                continue
            value = row[field]
            if isinstance(value, list):
                if any(not isinstance(item, str) or not item for item in value):
                    raise ValueError("CATALOG_ENDPOINT_INVALID")
            elif not isinstance(value, str):
                raise ValueError("CATALOG_ENDPOINT_INVALID")
        evidence = row.get("evidence_urls", [])
        if (not isinstance(evidence, list)
                or any(not isinstance(value, str) or not value for value in evidence)):
            raise ValueError("CATALOG_EVIDENCE_INVALID")
        row_id = row["id"]
        if not 1 <= row_id <= 565:
            raise ValueError("CATALOG_ROW_ID_INVALID")
        endpoints: list[dict[str, Any]] = []
        for field in URL_FIELDS:
            value = row.get(field)
            if isinstance(value, str) and value:
                endpoints.append(_endpoint(field, value))
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    if isinstance(item, str) and item:
                        endpoints.append(_endpoint(field, item, index=index))
        # Evidence URLs remain byte-for-byte strings and are explicitly not
        # source endpoints or authority to collect.
        if isinstance(evidence, list):
            for index, value in enumerate(evidence):
                if isinstance(value, str) and value:
                    endpoints.append({
                        "field": "evidence_urls",
                        "index": index,
                        "type": "provenance_reference_only",
                        "url": value,
                        "scheme": urlsplit(value).scheme.lower(),
                        "https_syntax_only": urlsplit(value).scheme.lower() == "https",
                        "runtime_eligible": False,
                        "runtime_ineligibility": "evidence_reference_not_source_admission",
                        "non_https_http_endpoint": urlsplit(value).scheme.lower() in {"http", "https"}
                        and urlsplit(value).scheme.lower() != "https",
                    })
        candidates.append({
            "candidate_id": f"spblo-catalog-2026-12-06-row-{row_id:04d}",
            "original_row_id": row_id,
            "row_sha256_canonical_json": hashlib.sha256(_row_bytes(row)).hexdigest(),
            "checked_on": row.get("checked_on") or row.get("checked_date"),
            "status": "disabled_unverified_candidate",
            "platform_handling": {
                "telegram": "channel_reference_only_no_generic_crawler",
                "max": "channel_reference_only_no_generic_crawler",
                "vk": "channel_reference_only_no_generic_crawler",
            },
            "policy": dict(FALSE_POLICY),
            "catalog_metadata": {
                key: row[key]
                for key in ("name", "category", "scope", "coverage", "topics", "source_type", "publisher_group")
                if isinstance(row.get(key), str)
            },
            "endpoints": endpoints,
        })

    ids = [row["original_row_id"] for row in candidates]
    if sorted(ids) != list(range(1, 566)):
        raise ValueError("CATALOG_ROW_IDS_NOT_EXACT")
    candidate_doc = {
        "format": "spblo-source-candidates-v1",
        "package_version": "0.15.28",
        "candidate_count": 565,
        "catalog_sha256": source_sha,
        "activation_performed": False,
        "source_admission_performed": False,
        "network_fetch_performed": False,
        "warning": (
            "Historical catalog metadata is not evidence of present access, rights, freshness, "
            "publisher grouping, consent, or permission to collect, translate, or republish. "
            "Every row and endpoint is inert; review and a separate authorized admission are required."
        ),
        "candidates": candidates,
    }
    provenance = {
        "format": "spblo-catalog-provenance-v1",
        "source_filename": input_path.name,
        "source_sha256": source_sha,
        "source_bytes": len(raw),
        "encoding": "UTF-8 with optional BOM accepted",
        "source_row_count": 565,
        "row_hash_method": "SHA-256 of UTF-8 canonical JSON (sorted keys, compact separators, no NaN) for each parsed source row",
        "checked_on_values": sorted({str(r.get("checked_on") or r.get("checked_date") or "") for r in rows}),
        "catalog_validation_limit": "Structural import only; does not establish current access, rights, freshness, endpoint behavior, or permission.",
        "network_fetch_performed": False,
        "activation_or_admission_performed": False,
    }
    return _json_bytes(candidate_doc), _json_bytes(provenance)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=INPUT)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--provenance", type=Path, default=PROVENANCE)
    args = parser.parse_args()
    candidate_bytes, provenance_bytes = build_artifacts(args.input)
    args.output.write_bytes(candidate_bytes)
    args.provenance.write_bytes(provenance_bytes)
    print(f"candidate_sha256={hashlib.sha256(candidate_bytes).hexdigest()}")
    print(f"provenance_sha256={hashlib.sha256(provenance_bytes).hexdigest()}")
    print("candidate_count=565 network_fetch_performed=false activation_performed=false")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
