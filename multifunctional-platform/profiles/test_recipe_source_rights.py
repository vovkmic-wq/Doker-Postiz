"""Read recipe licence evidence through the real S19 → S06 HTTP handlers and byte store."""

import hashlib
import json
import socket
import threading
import time
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest
import uvicorn
from artifact_store import VolumeAssetStore
from artifact_store_service import create_app
from recept_asset_store import ReceptAssetStore
from recept_http import ReceptHTTPClient
from recipe_source_rights import evidence_statement, review_source_rights
from test_recipe_rules_asset import seed_source_asset
from test_recipe_normalizer import request_fixture


@pytest.fixture
def live_assets(tmp_path):
    store = VolumeAssetStore(tmp_path / "store")
    token = "synthetic-reserve-worker-credential"
    app = create_app(store=store, signer=Ed25519PrivateKey.generate(), key_id="fixture",
                     credentials=[{"role": "S19", "subject": "reserve-worker",
                                   "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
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
        reader = ReceptHTTPClient(role="S19", services={"artifact-store": url}, tokens={"reserve-worker": token})
        try:
            yield store, ReceptAssetStore(reader)
        finally:
            reader.close()
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


def test_text_photo_video_rights_are_item_specific(live_assets):
    store, assets = live_assets
    original = seed_source_asset(store, b"synthetic recipe, photo and video")
    terms = seed_source_asset(store, b"synthetic licence text")
    url = "https://example.invalid/article"
    base = Path(__file__).parent
    recipe = request_fixture()[0]["original"]
    recipe["source"].update({"url": url, "source_id": "source", "original": original})
    policy = {"status": "verified", "basis": "test fixture", "evidence_hashes": [],
              "allowed_uses": ["full_translation", "image", "video"]}
    profile = json.loads((base / "examples/recipes.json").read_bytes())
    profile["sources"] = [{"source_id": "source", "kind": "rss", "enabled": False,
                           "url": "https://example.invalid/rss", "rights": policy,
                           "collector": {"max_items_per_run": 10, "language_hint": "en", "full_text": True}}]

    def statement(item_id, subject, item_url):
        rights = {"subject": subject, "decision": "verified", "scope": ["reproduce", "translate"],
                  "rights_holder": "Fixture author", "attribution": "Fixture author",
                  "terms": terms, "license_url": "https://example.invalid/terms", "restrictions": []}
        rights["proof"] = seed_source_asset(store, evidence_statement(original, url, item_id, item_url, rights))
        policy["evidence_hashes"].append(rights["proof"]["sha256"])
        return rights

    media = [{"media_id": key, "kind": kind, "url": url + "/" + key, "observed_in_original": True,
              "rights": statement(key, kind, url + "/" + key)} for key, kind in [("p", "photo"), ("v", "video")]]
    candidate = {"recipe": recipe, "canonical_url": url, "source_url": url, "author": "Fixture author",
                 "fetched_at": recipe["source"]["fetched_at"], "original": original, "media": media,
                 "text_rights": statement("text", "text", url), "extraction": original,
                 **{k: "0"*64 for k in ("source_identity_hash", "content_hash", "recipe_dedup_hash")}}
    current = {item: terms["sha256"] for item in ("text", "p", "v")}
    def review():
        result = review_source_rights(profile, candidate, current, assets)
        assert result["publishable"] is False
        return {k: v["decision"] for k, v in result["items"].items()}

    assert set(review().values()) == {"evidence_checked"}
    current["p"] = "f" * 64
    media[1]["observed_in_original"] = False
    assert review() == {"text": "evidence_checked", "p": "terms_unconfirmed", "v": "original_subject_mismatch"}
    current["p"] = terms["sha256"]
    media[0]["rights"]["proof"] = candidate["text_rights"]["proof"]
    assert review()["p"] == "evidence_mismatch"
    candidate["text_rights"]["scope"] = ["reproduce"]
    assert review()["text"] == "use_requires_review"
