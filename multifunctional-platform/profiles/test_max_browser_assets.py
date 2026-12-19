"""Synthetic S06 calls for MAX media reads and receipt evidence persistence."""

import base64
import hashlib

import pytest

from max_browser_assets import C05BrowserAssets


class FakeC05:
    def __init__(self, image=b"synthetic-image"):
        self.image = image
        self.written = bytearray()
        self.pins = []

    def head(self, principal, request):
        asset = request["asset"]
        return {"integrity": "verified", "asset": asset,
                "byte_length": len(self.image), "media_type": "image/png"}

    def read_chunk(self, principal, request):
        offset = request["offset"]
        data = self.image[offset:offset + request["max_bytes"]]
        return {"asset": request["asset"], "offset": offset,
                "byte_length": len(data), "total_bytes": len(self.image),
                "sha256": hashlib.sha256(data).hexdigest(),
                "data_base64": base64.b64encode(data).decode(),
                "eof": offset + len(data) >= len(self.image)}

    def begin(self, principal, request):
        self.spec = request["spec"]
        self.upload_id = "upload-1"
        return {"state": "upload", "upload": {
            "upload_id": self.upload_id, "next_offset": 0, "chunk_limit": 11}}

    def write_chunk(self, principal, request):
        chunk = base64.b64decode(request["data_base64"], validate=True)
        assert request["offset"] == len(self.written)
        assert request["byte_length"] == len(chunk)
        assert request["sha256"] == hashlib.sha256(chunk).hexdigest()
        self.written.extend(chunk)
        return {"next_offset": len(self.written)}

    def finalize(self, principal, request):
        digest = hashlib.sha256(self.written).hexdigest()
        return {"integrity": "verified", "byte_length": len(self.written),
                "receipt_id": "record-1",
                "asset": {"asset_id": "evidence-1", "revision": 1, "sha256": digest}}

    def pin(self, principal, request, *, signer, key_id):
        self.pins.append(request)
        return {"pin": request, "issuer": "artifact-store", "key_id": "managed-key",
                "signature": "opaque-signature"}


def test_s06_image_reads_check_every_chunk_and_total_hash():
    image = b"verified image bytes"
    ref = {"asset_id": "image-1", "revision": 1,
           "sha256": hashlib.sha256(image).hexdigest()}
    adapter = C05BrowserAssets(FakeC05(image), principal={"role": "S23"})
    assert adapter.read_image(ref) == (image, "image/png")


def test_s06_image_chunk_tampering_blocks_media_use():
    class Tampered(FakeC05):
        def read_chunk(self, principal, request):
            result = super().read_chunk(principal, request)
            result["sha256"] = "0" * 64
            return result

    image = b"verified image bytes"
    ref = {"asset_id": "image-1", "revision": 1,
           "sha256": hashlib.sha256(image).hexdigest()}
    with pytest.raises(ValueError, match="S23_IMAGE_CHUNK_INVALID"):
        C05BrowserAssets(Tampered(image), principal={"role": "S23"}).read_image(ref)


def test_s06_receipt_evidence_is_chunked_and_pinned_for_publishing():
    store = FakeC05()
    adapter = C05BrowserAssets(store, principal={"role": "S23"})
    evidence, pin = adapter.write_evidence({
        "effect": {"effect_id": "effect-123"},
        "browser_result": {"state": "confirmed", "external_id": "synthetic-only"},
    })
    assert evidence["asset_id"] == "evidence-1"
    assert hashlib.sha256(store.written).hexdigest() == evidence["sha256"]
    assert store.spec["metadata"] == {
        "kind": "delivery_evidence", "scope": "publishing",
        "privacy": "restricted", "rights_evidence": [],
    }
    assert store.pins[0]["scope"] == "publishing"
    assert pin["pin"]["asset"] == evidence
