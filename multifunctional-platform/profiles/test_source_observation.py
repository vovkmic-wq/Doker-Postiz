"""Synthetic contract and raw-before-cursor tests for SourceObservation/v1."""

import hashlib
import json
from pathlib import Path

import pytest

from source_observation import RawCaptureHTTP, build_source_observation, capture_and_commit


BODY = b"synthetic news response"
HASH = hashlib.sha256(BODY).hexdigest()
RIGHTS = {"status": "unknown", "basis": "not evaluated", "evidence_hashes": []}


class MemoryRawStore:
    def __init__(self):
        self.data = {}

    def put(self, content, *, expected_sha256):
        actual = hashlib.sha256(content).hexdigest()
        if actual != expected_sha256:
            raise ValueError("RAW_HASH_MISMATCH")
        asset_id = f"raw-{actual[:12]}"
        self.data[asset_id] = content
        return {"asset_id": asset_id, "sha256": actual, "size_bytes": len(content)}


def observation():
    return build_source_observation(
        instance_id="news-demo", source_id="source-1", cursor="cursor-old",
        url="https://example.test/news", fetched_at="2026-11-26T12:00:00Z",
        raw_sha256=HASH, parser_version="rss-v1", rights=RIGHTS,
        completeness="complete", published_at="2026-11-26T11:00:00+00:00",
    )


def test_observation_matches_platform_v1_schema_and_capture_commits_after_raw():
    root = Path(__file__).parents[1] / "contracts" / "platform-v1"
    schemas = json.loads((root / "schemas.json").read_text(encoding="utf-8"))
    from jsonschema import Draft202012Validator, FormatChecker

    envelope = observation()
    validator = Draft202012Validator(
        {"$ref": "#/$defs/source_observation", "$defs": schemas["$defs"]},
        format_checker=FormatChecker(),
    )
    assert list(validator.iter_errors(envelope)) == []
    raw = MemoryRawStore()
    calls = []

    def commit(value, receipt, cursor, revision):
        assert raw.data  # raw bytes are durable before any cursor transaction
        assert receipt["sha256"] == HASH
        calls.append((value, cursor, revision))
        body = json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")).encode("utf-8")
        return {"cursor": cursor, "cursor_revision": revision + 1,
                "observation_hash": hashlib.sha256(body).hexdigest()}

    result = capture_and_commit(content=BODY, raw_store=raw, observation=envelope,
                                next_cursor="cursor-next", expected_cursor_revision=4,
                                commit_page=commit)
    assert result["cursor_revision"] == 5
    assert result["cursor"] == "cursor-next"
    assert calls[0][2] == 4


def test_profile_rights_are_normalized_to_platform_contract_hashes():
    result = build_source_observation(
        instance_id="news-demo", source_id="source-1", cursor=None,
        url="https://example.test/news", fetched_at="2026-11-26T12:00:00Z",
        raw_sha256=HASH, parser_version="rss-v1",
        rights={"status": "verified", "basis": "synthetic grant",
                "evidence_hashes": ["b" * 64], "allowed_uses": ["summary"]},
        completeness="complete",
    )
    assert result["rights"] == {"status": "verified", "basis": "synthetic grant",
                                "evidence_hashes": ["sha256:" + "b" * 64]}


def test_raw_hash_or_store_receipt_failure_never_calls_cursor_commit():
    calls = []
    with pytest.raises(ValueError, match="RAW_HASH_MISMATCH"):
        capture_and_commit(content=b"different", raw_store=MemoryRawStore(),
                           observation=observation(), next_cursor="cursor-next",
                           expected_cursor_revision=4,
                           commit_page=lambda *args: calls.append(args))
    assert calls == []

    class BadReceipt:
        def put(self, content, *, expected_sha256):
            return {"asset_id": "unverified", "sha256": "wrong", "size_bytes": len(content)}

    with pytest.raises(ValueError, match="RAW_STORE_RECEIPT_INVALID"):
        capture_and_commit(content=BODY, raw_store=BadReceipt(), observation=observation(),
                           next_cursor="cursor-next", expected_cursor_revision=4,
                           commit_page=lambda *args: calls.append(args))
    assert calls == []


def test_unverified_cursor_commit_fails_closed():
    with pytest.raises(ValueError, match="SOURCE_PAGE_COMMIT_UNVERIFIED"):
        capture_and_commit(content=BODY, raw_store=MemoryRawStore(), observation=observation(),
                           next_cursor="cursor-next", expected_cursor_revision=4,
                           commit_page=lambda *_: {"cursor": "other", "cursor_revision": 5,
                                                   "observation_hash": "wrong"})


def test_raw_capture_does_not_retain_previous_body_after_not_modified_response():
    class HTTP:
        def __init__(self):
            self.responses = iter([
                (200, BODY, {"etag": '"v1"'}, "https://example.test/news"),
                (304, b"", {"etag": '"v1"'}, "https://example.test/news"),
            ])

        def get(self, url, headers=None):
            return next(self.responses)

    capture = RawCaptureHTTP(HTTP(), MemoryRawStore())
    capture.get("https://example.test/news")
    assert capture.last_capture["content"] == BODY
    assert capture.last_status == 200
    assert len(capture.captures) == 1
    capture.get("https://example.test/news")
    assert capture.last_capture is None
    assert capture.last_status == 304
    assert len(capture.captures) == 1


@pytest.mark.parametrize("changes,code", [
    ({"url": "http://user:secret@example.test/x"}, "OBSERVATION_URL_INVALID"),
    ({"fetched_at": "2026-11-26T12:00:00+03:00"}, "OBSERVATION_TIME_MUST_BE_UTC"),
    ({"completeness": "probably"}, "OBSERVATION_COMPLETENESS_INVALID"),
])
def test_observation_validation_rejects_invalid_fields(changes, code):
    fields = {"instance_id": "news-demo", "source_id": "source-1", "cursor": None,
              "url": "https://example.test/news", "fetched_at": "2026-11-26T12:00:00Z",
              "raw_sha256": HASH, "parser_version": "rss-v1", "rights": RIGHTS,
              "completeness": "complete"}
    fields.update(changes)
    with pytest.raises(ValueError, match=code):
        build_source_observation(**fields)
