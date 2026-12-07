"""Synthetic one-job E7 worker → C05/S06 → isolated QA wiring tests."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

import media_generation_store
import media_qa_service
import platform_entry
import yaml
from artifact_store import VolumeAssetStore
from media_candidate_gate import verify_image_bytes
from media_generation_worker import process_completed_job


ROOT = Path(__file__).parent


def _png() -> bytes:
    from io import BytesIO

    stream = BytesIO()
    Image.new("RGB", (16, 12), "#6183a5").save(stream, format="PNG")
    return stream.getvalue()


def _c05_record(content: bytes) -> dict:
    return {
        "asset": {"asset_id": "asset-media-worker", "revision": 1,
                  "sha256": hashlib.sha256(content).hexdigest()},
        "byte_length": len(content), "media_type": "image/png",
        "metadata": {"kind": "photo", "scope": "preparation", "privacy": "internal",
                     "rights_evidence": []},
        "metadata_revision": 1, "integrity": "verified", "receipt_id": "receipt-1",
        "finalized_at": "2026-11-27T10:00:00Z",
    }


def _qa(record, content, width, height):
    asset = record["asset"]
    candidate = {**asset, "media_type": record["media_type"],
                 "byte_length": len(content), "width": width, "height": height}
    result = verify_image_bytes(candidate, content)
    return {"version": "media-byte-qa-v1", "kind": "image", "state": result["state"],
            "publishable": False, "receipt": result["receipt"],
            "receipt_sha256": result["receipt_sha256"]}


def test_completed_durable_job_persists_readback_and_records_review_only_media_qa(
    tmp_path, monkeypatch
):
    content = _png()
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    digest = hashlib.sha256(content).hexdigest()
    asset_id = "provider-news-a-request-1"
    (output_dir / f"{asset_id}.png").write_bytes(content)
    job = {
        "state": "completed", "result": {"asset_id": asset_id, "sha256": digest,
        "byte_length": len(content), "media_type": "image/png", "rights_status": "unknown",
        "qa_status": "pending", "publishable": False},
    }
    monkeypatch.setattr(media_generation_store, "load_job", lambda *_args, **_kwargs: job)
    monkeypatch.setattr(media_generation_store, "load_events", lambda *_args, **_kwargs: [])
    recorded = {}

    def record_media_qa(_connection, **kwargs):
        recorded.update(kwargs)
        return {"state": "completed", "revision": 6}

    monkeypatch.setattr(media_generation_store, "record_media_qa", record_media_qa)
    result = process_completed_job(
        connection=object(), instance_id="news-a", request_id="request-1",
        output_dir=output_dir, c05_store=VolumeAssetStore(tmp_path / "c05"),
        qa_executor=_qa, validate_contract=lambda _asset: None,
        now=__import__("datetime").datetime(2026, 11, 27, tzinfo=__import__("datetime").UTC),
    )
    assert result["result"] == "media_qa_recorded"
    assert result["publishable"] is False
    assert result["rights"] == "unknown"
    assert result["qa"] == "pending"
    assert result["revision"] == 6
    assert recorded["c05_record"]["asset"]["sha256"] == digest
    assert recorded["qa_result"]["publishable"] is False


def test_worker_does_not_repeat_c05_or_qa_when_journal_has_media_qa(tmp_path, monkeypatch):
    monkeypatch.setattr(media_generation_store, "load_job", lambda *_args, **_kwargs: {
        "state": "completed", "result": {"publishable": False, "rights_status": "unknown",
                                            "qa_status": "pending"}})
    monkeypatch.setattr(media_generation_store, "load_events", lambda *_args, **_kwargs: [
        {"payload": {"media_qa": {"publishable": False}}}])

    class NoCalls:
        def begin(self, *_args):
            raise AssertionError("C05 must not be called for recorded QA")

    result = process_completed_job(
        connection=object(), instance_id="news-a", request_id="request-2",
        output_dir=tmp_path, c05_store=NoCalls(),
        qa_executor=lambda *_args: (_ for _ in ()).throw(AssertionError("QA repeated")),
        validate_contract=lambda _asset: None,
        now=__import__("datetime").datetime(2026, 11, 27, tzinfo=__import__("datetime").UTC),
    )
    assert result["result"] == "media_qa_already_recorded"


def test_worker_rejects_output_hash_mismatch_before_c05(tmp_path, monkeypatch):
    content = _png()
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    asset_id = "provider-news-a-request-3"
    (output_dir / f"{asset_id}.png").write_bytes(content)
    monkeypatch.setattr(media_generation_store, "load_job", lambda *_args, **_kwargs: {
        "state": "completed", "result": {"asset_id": asset_id, "sha256": "0" * 64,
        "byte_length": len(content), "media_type": "image/png", "rights_status": "unknown",
        "qa_status": "pending", "publishable": False}})
    monkeypatch.setattr(media_generation_store, "load_events", lambda *_args, **_kwargs: [])

    class NoCalls:
        def begin(self, *_args):
            raise AssertionError("C05 must not see unverified output")

    import pytest
    with pytest.raises(ValueError, match="MEDIA_WORKER_OUTPUT_INVALID"):
        process_completed_job(
            connection=object(), instance_id="news-a", request_id="request-3",
            output_dir=output_dir, c05_store=NoCalls(), qa_executor=_qa,
            validate_contract=lambda _asset: None,
            now=__import__("datetime").datetime(2026, 11, 27, tzinfo=__import__("datetime").UTC),
        )


def test_internal_qa_service_authenticates_and_binds_exact_c05_bytes(monkeypatch):
    content = _png()
    record = _c05_record(content)
    token = base64.b64encode(hashlib.sha256(content).digest()).decode("ascii")
    monkeypatch.setenv("MEDIA_QA_TOKEN_FILE", str(Path(__file__)))
    monkeypatch.setattr(media_qa_service, "_secret", lambda _path: token)
    app = media_qa_service.create_app()
    client = TestClient(app)
    payload = {"c05_record": record, "content_base64": base64.b64encode(content).decode("ascii"),
               "width": 16, "height": 12}
    denied = client.post("/v1/media/qa", json=payload)
    assert denied.status_code == 401
    accepted = client.post("/v1/media/qa", json=payload,
                           headers={"Authorization": "Bearer " + token})
    assert accepted.status_code == 200
    envelope = accepted.json()
    assert envelope["state"] == "image_bytes_verified"
    assert envelope["publishable"] is False
    assert envelope["receipt"]["asset_id"] == record["asset"]["asset_id"]
    assert envelope["receipt"]["sha256"] == record["asset"]["sha256"]

    payload["content_base64"] = base64.b64encode(content + b"tamper").decode("ascii")
    mismatch = client.post("/v1/media/qa", json=payload,
                           headers={"Authorization": "Bearer " + token})
    assert mismatch.status_code == 400


def test_compose_worker_and_qa_service_are_isolated_and_socket_free():
    compose = yaml.safe_load((ROOT / "compose.media-generation.yaml").read_text(encoding="utf-8"))
    services = compose["services"]
    worker = services["media-generation-worker"]
    qa = services["media-qa-service"]
    assert worker["restart"] == "no"
    assert worker["networks"] == ["editorial", "recept", "mediaqa"]
    assert qa["networks"] == ["mediaqa"]
    assert compose["networks"]["mediaqa"]["internal"] is True
    assert all("docker.sock" not in str(service.get("volumes", []))
               for service in (worker, qa))
    assert "ports" not in worker and "ports" not in qa
    assert worker["environment"]["MEDIA_QA_SERVICE_URL"] == "http://media-qa-service:8098"
    assert worker["environment"]["EDITORIAL_STORAGE_ADMISSION_MODE"] == "required"
    assert worker["environment"]["EDITORIAL_STORAGE_ADMISSION_INPUT_DIR"] == "/run/storage-admission"
    assert "storage_policy_public_key" in worker["secrets"]
    assert "storage_snapshot_public_key" in worker["secrets"]
    admission_mount = next(mount for mount in worker["volumes"]
                           if isinstance(mount, dict) and mount.get("target") == "/run/storage-admission")
    assert admission_mount["read_only"] is True
    assert admission_mount["bind"] == {"create_host_path": False}
    assert worker["volumes"][-1].endswith(":ro") is False
    assert platform_entry.ROLE_MODULES["media-generation"] == "media_generation_worker"
    assert platform_entry.ROLE_MODULES["media-qa-service"] == "media_qa_service"


def test_worker_healthcheck_does_not_require_external_configuration():
    from media_generation_worker import main
    assert main(["--healthcheck"]) == 0
