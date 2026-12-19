"""Static and deterministic checks for inert source-catalog import."""

from __future__ import annotations

import hashlib
import json
import socket
import sys
from pathlib import Path

import pytest


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "source-candidates"))
import catalog_import  # noqa: E402


def _source_rows():
    return json.loads(catalog_import.INPUT.read_bytes().decode("utf-8-sig"))


def test_bundled_catalog_import_is_deterministic_and_fully_inert(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network activity is forbidden during catalog import")

    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    candidate_bytes, provenance_bytes = catalog_import.build_artifacts()
    assert (candidate_bytes, provenance_bytes) == catalog_import.build_artifacts()
    assert candidate_bytes == catalog_import.OUTPUT.read_bytes()
    assert hashlib.sha256(candidate_bytes).hexdigest() == (
        "b896f1e1b3282bdf5cdd1cfb501999597e3fdae36854d26bcefa8bdbe566e29a"
    )

    candidates = json.loads(candidate_bytes)
    provenance = json.loads(provenance_bytes)
    source_bytes = catalog_import.INPUT.read_bytes()
    source_rows = _source_rows()
    assert provenance["source_sha256"] == hashlib.sha256(source_bytes).hexdigest()
    assert provenance["source_bytes"] == len(source_bytes)
    assert provenance["source_row_count"] == 565
    assert candidates["catalog_sha256"] == provenance["source_sha256"]
    assert candidates["candidate_count"] == len(candidates["candidates"]) == 565
    assert candidates["network_fetch_performed"] is False
    assert candidates["activation_performed"] is False
    assert provenance["network_fetch_performed"] is False
    assert provenance["activation_or_admission_performed"] is False

    assert [row["original_row_id"] for row in candidates["candidates"]] == list(range(1, 566))

    def assert_no_true_admission_flags(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if isinstance(child, bool) and any(
                    token in key.lower()
                    for token in ("allow", "permit", "right", "admit", "activat", "poll", "enable", "eligible")
                ):
                    assert child is False, (key, child)
                assert_no_true_admission_flags(child)
        elif isinstance(value, list):
            for child in value:
                assert_no_true_admission_flags(child)

    for candidate, source_row in zip(candidates["candidates"], source_rows, strict=True):
        assert candidate["status"] == "disabled_unverified_candidate"
        assert candidate["candidate_id"].endswith(f"{candidate['original_row_id']:04d}")
        assert len(candidate["row_sha256_canonical_json"]) == 64
        assert all(value is False for value in candidate["policy"].values())
        assert_no_true_admission_flags(candidate)
        by_field = {}
        for endpoint in candidate["endpoints"]:
            assert endpoint["runtime_eligible"] is False
            by_field.setdefault(endpoint["field"], []).append(endpoint)

        for field in catalog_import.URL_FIELDS:
            value = source_row.get(field)
            expected = value if isinstance(value, list) else ([value] if isinstance(value, str) and value else [])
            actual = by_field.get(field, [])
            assert [entry["url"] for entry in actual] == expected
            if isinstance(value, list):
                assert [entry["index"] for entry in actual] == list(range(len(expected)))
        expected_evidence = source_row.get("evidence_urls", [])
        actual_evidence = by_field.get("evidence_urls", [])
        assert [entry["url"] for entry in actual_evidence] == expected_evidence
        assert [entry["index"] for entry in actual_evidence] == list(range(len(expected_evidence)))
        assert all(endpoint["type"] == "regional_page_reference_only"
                   for endpoint in by_field.get("regional_pages", []))

    non_https = [
        endpoint
        for candidate in candidates["candidates"]
        for endpoint in candidate["endpoints"]
        if endpoint["non_https_http_endpoint"]
    ]
    assert non_https
    assert all(item["url"].startswith("http://") for item in non_https)


def test_generator_has_no_network_or_activation_imports():
    source = catalog_import.__file__
    text = Path(source).read_text(encoding="utf-8")
    for forbidden_name in ("requests", "httpx", "urllib.request", "socket.create_connection"):
        assert forbidden_name not in text


def test_catalog_mutation_requires_explicit_digest_pin(tmp_path):
    raw = catalog_import.INPUT.read_bytes()
    changed = tmp_path / catalog_import.INPUT.name
    changed.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="CATALOG_DIGEST_UNAPPROVED"):
        catalog_import.build_artifacts(changed)


def test_malformed_endpoint_is_rejected_after_reviewed_digest_is_updated(tmp_path, monkeypatch):
    raw = json.loads(catalog_import.INPUT.read_bytes().decode("utf-8-sig"))
    raw[0]["rss"] = ["https://example.invalid/feed", 17]
    changed_bytes = json.dumps(raw, ensure_ascii=False).encode("utf-8")
    changed = tmp_path / catalog_import.INPUT.name
    changed.write_bytes(changed_bytes)
    monkeypatch.setattr(catalog_import, "APPROVED_INPUT_SHA256",
                        hashlib.sha256(changed_bytes).hexdigest())
    with pytest.raises(ValueError, match="CATALOG_ENDPOINT_INVALID"):
        catalog_import.build_artifacts(changed)


@pytest.mark.parametrize("first_row", [
    '{"id":1,"id":1}',
    '{"id":1,"nested":{"level":{"duplicate":1,"duplicate":2}}}',
])
def test_duplicate_json_keys_at_any_depth_are_rejected_after_synthetic_sha_pin(
    first_row, tmp_path, monkeypatch,
):
    raw = ("[" + first_row + "," + ",".join(
        json.dumps({"id": row_id}, separators=(",", ":")) for row_id in range(2, 566)
    ) + "]").encode("utf-8")
    changed = tmp_path / catalog_import.INPUT.name
    changed.write_bytes(raw)
    monkeypatch.setattr(catalog_import, "APPROVED_INPUT_SHA256", hashlib.sha256(raw).hexdigest())
    with pytest.raises(ValueError, match="CATALOG_DUPLICATE_JSON_KEY"):
        catalog_import.build_artifacts(changed)
