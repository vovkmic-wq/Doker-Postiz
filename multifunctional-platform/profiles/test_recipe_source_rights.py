"""Read recipe licence evidence through the real S19 → S06 HTTP handlers and byte store."""

import base64
import hashlib
from io import BytesIO
import json
import socket
import threading
import time
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PIL import Image
import pytest
import uvicorn
from artifact_store import VolumeAssetStore
from artifact_store_service import create_app
from recept_asset_store import ReceptAssetStore
from recept_http import ReceptHTTPClient
from recept_http import ReceptReadFailed
from recipe_source_rights import _archive_matches, evidence_statement, review_source_rights
from test_recipe_rules_asset import seed_source_asset
from test_recipe_normalizer import request_fixture


@pytest.fixture
def live_assets(tmp_path):
    store = VolumeAssetStore(tmp_path / "store")
    credential_value = "synthetic-reserve-worker-credential"
    app = create_app(store=store, signer=Ed25519PrivateKey.generate(), key_id="fixture",
                     credentials=[{"role": "S19", "subject": "reserve-worker",
                                   "token_sha256": hashlib.sha256(credential_value.encode()).hexdigest(),
                                   "read_scopes": ["preparation"], "write_scopes": []}])
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert server.started
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        reader = ReceptHTTPClient(role="S19", services={"artifact-store": url},
                                  tokens={"reserve-worker": credential_value})
        try:
            yield store, ReceptAssetStore(reader)
        finally:
            reader.close()
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


def test_text_photo_video_rights_are_item_specific(live_assets):
    store, assets = live_assets
    image = BytesIO()
    Image.new("RGB", (12, 8), (40, 100, 30)).save(image, format="PNG")
    photo_bytes = image.getvalue()
    photo_digest = hashlib.sha256(photo_bytes).hexdigest()
    url = "https://example.invalid/article"
    photo_url = f"{url}/images/{photo_digest}.png"
    video_url = f"{url}/video"
    original = seed_source_asset(
        store, f'<article>Synthetic recipe <img src="{photo_url}"><video src="{video_url}"></video></article>'.encode(),
    )
    terms = seed_source_asset(store, b"synthetic licence text")
    photo_terms = seed_source_asset(store, b"synthetic photo licence terms")
    base = Path(__file__).parent
    recipe = request_fixture()[0]["original"]
    recipe["source"].update({"url": url, "source_id": "source", "original": original})
    policy = {"status": "verified", "basis": "test fixture", "evidence_hashes": [],
              "allowed_uses": ["full_translation", "image", "video"]}
    profile = json.loads((base / "examples/recipes.json").read_bytes())
    profile["sources"] = [{"source_id": "source", "kind": "rss", "enabled": False,
                           "url": "https://example.invalid/rss", "rights": policy,
                           "collector": {"max_items_per_run": 10, "language_hint": "en", "full_text": True}}]

    def statement(item_id, subject, item_url, observed_in_original=True):
        rights = {"subject": subject, "decision": "verified", "scope": ["reproduce", "translate"],
                  "rights_holder": "Fixture author", "attribution": "Fixture author",
                  "terms": photo_terms if subject == "photo" else terms,
                  "license_url": "https://example.invalid/terms", "restrictions": []}
        rights["proof"] = seed_source_asset(
            store, evidence_statement(original, url, item_id, item_url, rights,
                                      observed_in_original=observed_in_original)
        )
        policy["evidence_hashes"].append(rights["proof"]["sha256"])
        return rights

    media = [{"media_id": key, "kind": kind, "url": media_url, "observed_in_original": True,
              "rights": statement(key, kind, media_url)}
             for key, kind, media_url in [("p", "photo", photo_url), ("v", "video", video_url)]]
    photo_proof = media[0]["rights"]["proof"]
    opening_photo = seed_source_asset(store, photo_bytes, media_type="image/png", kind="photo",
                                      rights_evidence=(photo_proof, photo_terms))
    assert _archive_matches(assets, opening_photo) is True
    head = assets.head({}, {"asset": opening_photo})
    assert head["asset"]["sha256"] == photo_digest
    assert head["media_type"] == "image/png"
    assert head["metadata"]["kind"] == "photo"
    assert head["metadata"]["rights_evidence"] == [photo_proof, photo_terms]
    candidate = {"recipe": recipe, "canonical_url": url, "source_url": url, "author": "Fixture author",
                 "fetched_at": recipe["source"]["fetched_at"], "original": original, "media": media,
                 "text_rights": statement("text", "text", url), "extraction": original,
                 **{k: "0"*64 for k in ("source_identity_hash", "content_hash", "recipe_dedup_hash")}}
    current = {"text": terms["sha256"], "p": photo_terms["sha256"], "v": terms["sha256"]}
    def review():
        result = review_source_rights(profile, candidate, current, assets)
        assert result["publishable"] is False
        return {k: v["decision"] for k, v in result["items"].items()}

    assert set(review().values()) == {"evidence_checked"}
    changed_terms = seed_source_asset(store, b"synthetic photo licence withdrawn")
    current["p"] = changed_terms["sha256"]
    assert review() == {"text": "evidence_checked", "p": "terms_unconfirmed", "v": "evidence_checked"}
    media[1]["observed_in_original"] = False
    assert review() == {"text": "evidence_checked", "p": "terms_unconfirmed", "v": "original_subject_mismatch"}
    current["p"] = photo_terms["sha256"]
    media[0]["url"] = f"{url}/images/{'0' * 64}.png"
    assert review()["p"] == "evidence_mismatch"
    media[0]["url"] = photo_url
    media[0]["rights"]["proof"] = candidate["text_rights"]["proof"]
    assert review()["p"] == "evidence_mismatch"
    candidate["text_rights"]["scope"] = ["reproduce"]
    assert review()["text"] == "use_requires_review"


def test_false_media_observation_cannot_be_flipped_to_true(live_assets):
    store, assets = live_assets
    original = seed_source_asset(store, b"synthetic original")
    terms = seed_source_asset(store, b"synthetic terms")
    url = "https://example.invalid/article"
    base = Path(__file__).parent
    recipe = request_fixture()[0]["original"]
    recipe["source"].update({"url": url, "source_id": "source", "original": original})
    policy = {"status": "verified", "basis": "fixture", "evidence_hashes": [],
              "allowed_uses": ["full_translation", "image"]}
    profile = json.loads((base / "examples/recipes.json").read_bytes())
    profile["sources"] = [{"source_id": "source", "kind": "rss", "enabled": False,
                           "url": "https://example.invalid/rss", "rights": policy,
                           "collector": {"max_items_per_run": 10, "language_hint": "en", "full_text": True}}]
    rights = {"subject": "photo", "decision": "verified", "scope": ["reproduce"],
              "rights_holder": "Fixture", "attribution": "Fixture", "terms": terms,
              "license_url": "https://example.invalid/terms", "restrictions": []}
    proof = seed_source_asset(
        store, evidence_statement(original, url, "photo-1", url + "/photo", rights,
                                  observed_in_original=False)
    )
    policy["evidence_hashes"].append(proof["sha256"])
    rights["proof"] = proof
    candidate = {"recipe": recipe, "canonical_url": url, "source_url": url, "author": "Fixture",
                 "fetched_at": recipe["source"]["fetched_at"], "original": original,
                 "media": [{"media_id": "photo-1", "kind": "photo", "url": url + "/photo",
                            "observed_in_original": False, "rights": rights}],
                     "text_rights": {"subject": "text", "decision": "unverified",
                                     "scope": ["reproduce", "translate"],
                                     "rights_holder": "Fixture", "attribution": "Fixture", "terms": terms,
                                 "license_url": "https://example.invalid/terms", "restrictions": [],
                                 "proof": proof},
                 "extraction": original,
                 **{k: "0"*64 for k in ("source_identity_hash", "content_hash", "recipe_dedup_hash")}}
    current = {"photo-1": terms["sha256"], "text": terms["sha256"]}
    with pytest.raises(ValueError, match="RECIPE_TERMS_OBSERVATION_INVALID"):
        review_source_rights(profile, candidate, None, assets)
    with pytest.raises(ValueError, match="RECIPE_TERMS_OBSERVATION_INVALID"):
        review_source_rights(profile, candidate, {"photo-1": "bad"}, assets)
    def review():
        return review_source_rights(profile, candidate, current, assets)["items"]["photo-1"]["decision"]

    assert review() == "original_subject_mismatch"
    candidate["media"][0]["observed_in_original"] = True
    assert review() == "evidence_mismatch"


class _ChunkStore:
    def __init__(self, ref, data, corrupt=None):
        self.ref, self.data, self.corrupt = ref, data, corrupt

    def head(self, _principal, _request):
        return {"asset": self.ref, "integrity": "verified", "byte_length": len(self.data)}

    def read_chunk(self, _principal, request):
        offset, length = request["offset"], request["max_bytes"]
        raw = self.data[offset:offset + length]
        chunk = {"asset": self.ref, "offset": offset, "byte_length": len(raw),
                 "total_bytes": len(self.data), "sha256": hashlib.sha256(raw).hexdigest(),
                 "data_base64": base64.b64encode(raw).decode("ascii"),
                 "eof": offset + len(raw) >= len(self.data)}
        if self.corrupt:
            chunk[self.corrupt] = {"byte_length": 1, "total_bytes": len(self.data) + 1, "sha256": "0" * 64,
                                   "eof": False, "offset": True, "data_base64": "!"}.get(self.corrupt)
        return chunk


@pytest.mark.parametrize("field", ["byte_length", "total_bytes", "sha256", "eof", "offset", "data_base64"])
def test_c05_chunk_metadata_and_exact_length_are_checked(field):
    data = b"four"
    ref = {"asset_id": "fixture", "revision": 1, "sha256": hashlib.sha256(data).hexdigest()}
    assert _archive_matches(_ChunkStore(ref, data), ref) is True
    assert _archive_matches(_ChunkStore(ref, data, corrupt=field), ref) is False


def test_c05_read_transport_failure_is_structured_unavailable():
    class Unavailable(_ChunkStore):
        def head(self, _principal, _request):
            raise ReceptReadFailed("REMOTE_READ_FAILED")

    data = b"fixture"
    ref = {"asset_id": "fixture", "revision": 1, "sha256": hashlib.sha256(data).hexdigest()}
    assert _archive_matches(Unavailable(ref, data), ref) is None
