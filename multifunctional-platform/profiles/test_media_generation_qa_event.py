"""Offline shape/idempotency tests for append-only generation QA evidence."""

import hashlib
import io
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image
import pytest

from artifact_store import VolumeAssetStore
from generated_media_c05_qa import persist_and_inspect
from media_asset_adapter import MediaAssetAdapterError
from media_qa_runner import inspect
from media_generation_store import MediaGenerationStoreError, record_media_qa


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class _Cursor:
    def __init__(self, db):
        self.db = db
        self.row = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, args=()):
        if query.startswith("SELECT request_sha256,state,snapshot"):
            self.row = ("f" * 64, self.db.state, {"media_kind": "image"},
                        "remote-job-1", self.db.result, self.db.revision,
                        datetime.now(timezone.utc), datetime.now(timezone.utc))
        elif query.startswith("SELECT state,revision,remote_job_id,snapshot"):
            self.row = (self.db.state, self.db.revision, "remote-job-1", {"media_kind": "image"})
        elif "event_id=%s" in query:
            event = next((item for item in self.db.events if item["event_id"] == args[2]), None)
            self.row = None if event is None else (event["revision"], event["state"], event["payload"])
        elif "payload ? %s" in query:
            event = next((item for item in self.db.events
                          if args[2] in item["payload"]), None)
            self.row = None if event is None else (event["revision"], event["state"], event["payload"])
        elif query.startswith("UPDATE editorial_media.generation_jobs"):
            self.db.state, self.db.revision = args[0], args[3]
            self.row = None
        elif query.startswith("INSERT INTO editorial_media.generation_events"):
            payload = json.loads(args[5])
            self.db.events.append({"instance_id": args[0], "request_id": args[1],
                                   "revision": args[2], "event_id": args[3],
                                   "state": args[4], "payload": payload})
            self.row = None
        else:
            raise AssertionError(f"unexpected SQL: {query}")

    def fetchone(self):
        return self.row


class _Connection:
    def __init__(self, result):
        self.state, self.revision, self.result = "completed", 4, result
        self.events = []

    class _Transaction:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def transaction(self):
        return self._Transaction()

    def cursor(self):
        return _Cursor(self)


def _evidence(width=640):
    digest = "a" * 64
    c05 = {"asset": {"asset_id": "media-1", "revision": 2, "sha256": digest},
           "byte_length": 100, "media_type": "image/png",
           "metadata": {"kind": "photo", "scope": "preparation", "privacy": "internal",
                        "rights_evidence": []}, "metadata_revision": 1,
           "integrity": "verified", "receipt_id": "receipt-1",
           "finalized_at": "2026-11-27T10:00:00Z"}
    receipt = {"asset_id": "media-1", "revision": 2, "sha256": digest,
               "media_type": "image/png", "byte_length": 100,
               "width": width, "height": 360,
               "check": "pillow-decode-and-verify-v1"}
    qa = {"version": "media-byte-qa-v1", "kind": "image",
          "state": "image_bytes_verified", "publishable": False,
          "receipt": receipt,
          "receipt_sha256": hashlib.sha256(_canonical(receipt).encode()).hexdigest()}
    result = {"asset_id": "provider-asset", "sha256": digest, "byte_length": 100,
              "media_type": "image/png", "rights_status": "unknown", "qa_status": "pending",
              "publishable": False, "actual_usage": {"elapsed_ms": 1,
                  "cost": {"amount": "0", "currency": "USD"}, "resource_ref": "synthetic"}}
    return c05, qa, result


def _test_qa(record, content, width, height):
    candidate = {**record["asset"], "media_type": record["media_type"],
                 "byte_length": len(content), "width": width, "height": height}
    with tempfile.TemporaryDirectory(prefix="test-journal-qa-") as directory:
        root = Path(directory)
        (root / "candidate.json").write_text(
            json.dumps({"kind": "image", "candidate": candidate}), encoding="utf-8")
        (root / "asset.bin").write_bytes(content)
        return inspect(root)


def test_media_qa_event_is_append_only_idempotent_and_preserves_result():
    c05, qa, result = _evidence()
    db = _Connection(result)
    now = datetime.now(timezone.utc)
    first = record_media_qa(db, instance_id="news", request_id="job-1", c05_record=c05,
                            qa_result=qa, validate_contract=lambda _asset: None, now=now)
    assert first["state"] == "completed" and first["revision"] == 5
    event = db.events[0]
    assert event["payload"]["media_qa"]["qa_result"] == qa
    assert event["payload"]["media_qa"]["publishable"] is False
    assert event["payload"]["media_qa"]["evidence_trust"] == "caller_asserted_structure_validated"
    assert db.result == result

    replay = record_media_qa(db, instance_id="news", request_id="job-1", c05_record=c05,
                             qa_result=qa, validate_contract=lambda _asset: None, now=now)
    assert replay["result"] == "duplicate"
    assert len(db.events) == 1


def test_media_qa_event_rejects_changed_or_unbound_receipt():
    c05, qa, result = _evidence()
    db = _Connection(result)
    now = datetime.now(timezone.utc)
    record_media_qa(db, instance_id="news", request_id="job-1", c05_record=c05,
                    qa_result=qa, validate_contract=lambda _asset: None, now=now)
    changed = _evidence(width=641)[1]
    with pytest.raises(MediaGenerationStoreError, match="MEDIA_QA_EVIDENCE_CONFLICT"):
        record_media_qa(db, instance_id="news", request_id="job-1", c05_record=c05,
                        qa_result=changed, validate_contract=lambda _asset: None, now=now)
    assert len(db.events) == 1


def test_media_qa_event_refuses_result_hash_mismatch():
    c05, qa, result = _evidence()
    db = _Connection({**result, "sha256": "b" * 64})
    with pytest.raises(MediaGenerationStoreError, match="MEDIA_QA_EVIDENCE_INVALID"):
        record_media_qa(db, instance_id="news", request_id="job-1", c05_record=c05,
                        qa_result=qa, validate_contract=lambda _asset: None,
                        now=datetime.now(timezone.utc))


def test_c05_qa_composition_appends_evidence_to_generation_journal(tmp_path):
    image = io.BytesIO()
    Image.new("RGB", (32, 24), (5, 30, 90)).save(image, format="PNG")
    raw = image.getvalue()
    digest = hashlib.sha256(raw).hexdigest()
    result = {"asset_id": "provider-job-1", "sha256": digest,
              "byte_length": len(raw), "media_type": "image/png",
              "rights_status": "unknown", "qa_status": "pending", "publishable": False,
              "actual_usage": {"elapsed_ms": 1,
                  "cost": {"amount": "0", "currency": "USD"}, "resource_ref": "synthetic"}}
    db = _Connection(result)
    output = persist_and_inspect(
        VolumeAssetStore(tmp_path / "c05"),
        {"subject": "media-writer", "read_scopes": ["preparation"],
         "write_scopes": ["preparation"]}, raw,
        instance_id="news", request_id="job-1", width=32, height=24,
        validate_contract=lambda _asset: None, qa_executor=_test_qa, journal_connection=db,
        now=datetime.now(timezone.utc),
    )
    event = db.events[0]["payload"]["media_qa"]
    assert output["asset_ref"] == event["asset_ref"]
    assert output["qa_result"] == event["qa_result"]
    assert event["publishable"] is False and event["state"] == "review_only"


def test_invalid_qa_receipt_does_not_append_journal_event(tmp_path):
    image = io.BytesIO()
    Image.new("RGB", (32, 24), (5, 30, 90)).save(image, format="PNG")
    raw = image.getvalue()
    digest = hashlib.sha256(raw).hexdigest()
    result = {"asset_id": "provider-job-1", "sha256": digest,
              "byte_length": len(raw), "media_type": "image/png",
              "rights_status": "unknown", "qa_status": "pending", "publishable": False,
              "actual_usage": {"elapsed_ms": 1,
                  "cost": {"amount": "0", "currency": "USD"}, "resource_ref": "synthetic"}}
    db = _Connection(result)
    with pytest.raises(MediaAssetAdapterError):
        persist_and_inspect(
            VolumeAssetStore(tmp_path / "c05"),
            {"subject": "media-writer", "read_scopes": ["preparation"],
             "write_scopes": ["preparation"]}, raw,
            instance_id="news", request_id="job-invalid-qa", width=32, height=24,
            validate_contract=lambda _asset: None,
            qa_executor=lambda *_args: {"version": "tampered"},
            journal_connection=db, now=datetime.now(timezone.utc),
        )
    assert db.events == [] and db.result == result
