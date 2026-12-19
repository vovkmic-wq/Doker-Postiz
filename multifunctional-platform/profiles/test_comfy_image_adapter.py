"""Синтетические проверки адаптера изображений ComfyUI для E7."""

import hashlib

import httpx
import pytest

from comfy_image_adapter import ComfyImageAdapter, ComfyImageError, is_safe_output_subfolder
from max_postiz_agent.config import AgentError


class Backend:
    def __init__(self, transport, *, submit_error=None, remote_id="job-1"):
        self.client = httpx.Client(transport=transport, trust_env=False, follow_redirects=False)
        self.base_url = "http://comfy.test"
        self.options = {"workflow_sha256": "a" * 64}
        self.binding_hash = "b" * 64
        self.submit_error = submit_error
        self.remote_id = remote_id
        self.submit_calls = 0

    def submit(self, scene, request_id, seed):
        self.submit_calls += 1
        if self.submit_error:
            raise self.submit_error
        return self.remote_id

    def reconcile(self, request_id):
        return self.remote_id if request_id == "request-1" else None

    def configuration(self):
        return {}

    def close(self):
        self.client.close()


def test_submit_binds_request_provenance_and_calls_existing_backend_once():
    backend = Backend(httpx.MockTransport(lambda request: httpx.Response(200)))
    adapter = ComfyImageAdapter(backend)
    result = adapter.submit({"prompt": "synthetic image prompt"}, "request-1", 42)
    assert backend.submit_calls == 1
    assert result == {
        "request_id": "request-1",
        "remote_job_id": "job-1",
        "state": "submitted",
        "prompt_sha256": hashlib.sha256(b"synthetic image prompt").hexdigest(),
        "workflow_sha256": "a" * 64,
        "backend_binding_sha256": "b" * 64,
        "seed": 42,
        "publishable": False,
    }
    backend.close()


def test_unknown_submission_is_preserved_without_automatic_resubmission():
    backend = Backend(
        httpx.MockTransport(lambda request: httpx.Response(200)),
        submit_error=AgentError("VIDEO_SUBMIT_UNKNOWN"),
    )
    adapter = ComfyImageAdapter(backend)
    with pytest.raises(ComfyImageError, match="IMAGE_SUBMIT_UNKNOWN"):
        adapter.submit({"prompt": "synthetic"}, "request-1", 42)
    assert backend.submit_calls == 1
    assert adapter.reconcile("request-1")["state"] == "reconciled"
    assert backend.submit_calls == 1
    assert adapter.reconcile("request-unknown")["state"] == "unknown"
    backend.close()


def test_reconcile_with_evidence_hashes_raw_history_and_queue_and_classifies_matches():
    history = {"job-1": {"prompt": [0, "job-1", "workflow", {"max_request_id": "request-1"}]}}

    def handler(request):
        if request.url.path == "/history":
            return httpx.Response(200, json=history)
        if request.url.path == "/queue":
            return httpx.Response(200, json={"queue_running": [], "queue_pending": []})
        return httpx.Response(404)

    backend = Backend(httpx.MockTransport(handler))
    result = ComfyImageAdapter(backend).reconcile_with_evidence("request-1")
    assert result["decision"] == "found"
    assert result["remote_job_id"] == "job-1"
    assert result["evidence"]["matches"] == 1
    history_raw = httpx.Response(200, json=history).content
    queue_raw = httpx.Response(200, json={"queue_running": [], "queue_pending": []}).content
    framed_raw = (
        len(history_raw).to_bytes(8, "big")
        + history_raw
        + len(queue_raw).to_bytes(8, "big")
        + queue_raw
    )
    expected_hash = hashlib.sha256(framed_raw).hexdigest()
    assert result["evidence"]["evidence_sha256"] == expected_hash
    backend.close()

    ambiguous = {
        "job-1": {"prompt": [0, "job-1", "w", {"max_request_id": "request-1"}]},
        "job-2": {"prompt": [0, "job-2", "w", {"max_request_id": "request-1"}]},
    }
    backend = Backend(
        httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json=ambiguous
                if request.url.path == "/history"
                else {"queue_running": [], "queue_pending": []},
            )
        )
    )
    result = ComfyImageAdapter(backend).reconcile_with_evidence("request-1")
    assert result["decision"] == "ambiguous" and result["remote_job_id"] is None
    backend.close()


def test_poll_accepts_one_image_and_rejects_ambiguous_or_unsafe_output():
    histories = {
        "job-1": {
            "status": {"completed": True},
            "outputs": {
                "1": {"images": [{"filename": "frame.webp", "subfolder": "", "type": "output"}]}
            },
        }
    }
    backend = Backend(
        httpx.MockTransport(lambda request: httpx.Response(200, json={"job-1": histories["job-1"]}))
    )
    adapter = ComfyImageAdapter(backend)
    raw_history = httpx.Response(200, json={"job-1": histories["job-1"]}).content
    assert adapter.poll("job-1") == {
        "state": "completed",
        "asset": {"filename": "frame.webp", "subfolder": "", "type": "output"},
        "evidence_sha256": hashlib.sha256(len(raw_history).to_bytes(8, "big") + raw_history).hexdigest(),
        "publishable": False,
    }
    backend.client.close()

    backend = Backend(
        httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "job-1": {
                        "status": {"completed": True},
                        "outputs": {
                            "1": {
                                "images": [
                                    {"filename": "a.png", "subfolder": "", "type": "output"},
                                    {"filename": "b.png", "subfolder": "", "type": "output"},
                                ]
                            }
                        },
                    }
                },
            )
        )
    )
    with pytest.raises(ComfyImageError, match="IMAGE_OUTPUT_AMBIGUOUS"):
        ComfyImageAdapter(backend).poll("job-1")
    backend.close()

    backend = Backend(
        httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "job-1": {
                        "status": {"completed": True},
                        "outputs": {
                            "1": {
                                "images": [
                                    {"filename": "../escape.png", "subfolder": "", "type": "output"}
                                ]
                            }
                        },
                    }
                },
            )
        )
    )
    with pytest.raises(ComfyImageError, match="IMAGE_OUTPUT_PATH_INVALID"):
        ComfyImageAdapter(backend).poll("job-1")
    backend.close()


def test_download_is_bounded_atomic_no_replace_and_reports_unverified_rights(tmp_path):
    payload = b"synthetic-image-bytes"
    backend = Backend(httpx.MockTransport(lambda request: httpx.Response(200, content=payload)))
    adapter = ComfyImageAdapter(backend)
    asset = {"filename": "image.png", "subfolder": "", "type": "output"}
    receipt = adapter.download(asset, "asset-1", tmp_path)
    assert open(receipt["path"], "rb").read() == payload
    assert receipt["byte_length"] == len(payload)
    assert receipt["sha256"] == hashlib.sha256(payload).hexdigest()
    assert receipt["rights_status"] == "unknown"
    assert receipt["qa_status"] == "pending"
    assert receipt["publishable"] is False
    with pytest.raises(ComfyImageError, match="IMAGE_ASSET_ALREADY_EXISTS"):
        adapter.download(asset, "asset-1", tmp_path)
    backend.close()


def test_download_rejects_oversize_output_and_never_publishes_partial_file(tmp_path):
    backend = Backend(httpx.MockTransport(lambda request: httpx.Response(200, content=b"12345")))
    adapter = ComfyImageAdapter(backend, max_bytes=4)
    with pytest.raises(ComfyImageError, match="IMAGE_TOO_LARGE"):
        adapter.download(
            {"filename": "image.jpg", "subfolder": "", "type": "output"}, "asset-1", tmp_path
        )
    assert not (tmp_path / "asset-1.jpg").exists()
    backend.close()


@pytest.mark.parametrize("subfolder", [
    "x" * 513,
    "/absolute",
    "../traversal",
    "/".join(["nested"] * 17),
    "folder/\x00name",
    "folder/\u0085name",
])
def test_poll_rejects_unbounded_or_unsafe_subfolder_before_accepting_asset(subfolder):
    backend = Backend(httpx.MockTransport(lambda request: httpx.Response(200, json={
        "job-1": {"status": {"completed": True}, "outputs": {
            "1": {"images": [{"filename": "image.png", "subfolder": subfolder,
                               "type": "output"}]},
        }},
    })))
    with pytest.raises(ComfyImageError, match="IMAGE_OUTPUT_PATH_INVALID"):
        ComfyImageAdapter(backend).poll("job-1")
    backend.close()


def test_output_subfolder_rejects_non_utf8_surrogate():
    assert is_safe_output_subfolder("folder/\ud800") is False


@pytest.mark.parametrize("subfolder", ["x" * 513, "/absolute", "../traversal"])
def test_download_rejects_unbounded_or_unsafe_subfolder_before_http(subfolder, tmp_path):
    backend = Backend(httpx.MockTransport(lambda request: pytest.fail("unsafe output must not issue HTTP")))
    with pytest.raises(ComfyImageError, match="IMAGE_OUTPUT_PATH_INVALID"):
        ComfyImageAdapter(backend).download(
            {"filename": "image.png", "subfolder": subfolder, "type": "output"}, "asset-1", tmp_path
        )
    backend.close()
