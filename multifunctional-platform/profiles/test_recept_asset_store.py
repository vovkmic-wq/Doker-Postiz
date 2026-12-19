"""Synthetic S06 HTTP integration for the existing C05 recipe adapter."""

import base64
import hashlib
import json

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from recept_asset_store import ReceptAssetStore
from recept_http import ReceptHTTPClient
from recipe_rules_asset import C05RecipeRulesAdapter
import recipe_normalizer


PREPARATION = {
    "subject": "recipe-normalizer",
    "read_scopes": ["preparation"],
    "write_scopes": ["preparation"],
}


def test_existing_c05_rules_adapter_runs_over_contract_s06_without_local_volume():
    signing_key = Ed25519PrivateKey.generate()
    calls = []
    staged = {"offset": 0, "spec": None}
    finalized = None
    pinned = {}

    def handler(request):
        nonlocal finalized
        calls.append(request)
        body = json.loads(request.content)
        path = request.url.path
        if path.endswith("/begin"):
            staged["spec"] = body["spec"]
            if finalized:
                return httpx.Response(200, json={"state": "finalized", "record": finalized})
            return httpx.Response(
                200,
                json={
                    "state": "staging",
                    "upload": {
                        "upload_id": "upload-rules-synthetic",
                        "byte_length": body["spec"]["byte_length"],
                        "next_offset": staged["offset"],
                        "chunk_limit": 262144,
                        "expires_at": "2026-11-26T12:00:00Z",
                    },
                },
            )
        if path.endswith("/write-chunk"):
            chunk = base64.b64decode(body["data_base64"])
            assert hashlib.sha256(chunk).hexdigest() == body["sha256"]
            assert body["offset"] == staged["offset"]
            staged["offset"] += len(chunk)
            return httpx.Response(
                200,
                json={
                    "upload_id": body["upload_id"],
                    "offset": body["offset"],
                    "byte_length": len(chunk),
                    "next_offset": staged["offset"],
                },
            )
        if path.endswith("/finalize"):
            spec = staged["spec"]
            finalized = {
                "asset": {
                    "asset_id": "asset-cooking-rules-v2",
                    "revision": 1,
                    "sha256": spec["sha256"],
                },
                "byte_length": spec["byte_length"],
                "media_type": spec["media_type"],
                "metadata": spec["metadata"],
                "metadata_revision": 1,
                "integrity": "verified",
                "receipt_id": "receipt-cooking-rules-v2",
                "finalized_at": "2026-11-26T12:00:00Z",
            }
            return httpx.Response(200, json=finalized)
        if path.endswith("/pin"):
            unsigned = {
                "pin": body,
                "pinned_at": "2026-11-26T12:00:00Z",
                "issuer": "artifact-store",
                "key_id": "synthetic-s06-key",
            }
            raw = json.dumps(
                unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            signature = base64.urlsafe_b64encode(signing_key.sign(raw)).decode("ascii").rstrip("=")
            pinned[body["reference_id"]] = {**unsigned, "signature": signature}
            return httpx.Response(200, json=pinned[body["reference_id"]])
        raise AssertionError(f"unexpected S06 path: {path}")

    transport = httpx.Client(transport=httpx.MockTransport(handler))
    client = ReceptHTTPClient(
        role="S08",
        services={"artifact-store": "http://artifact-store:8000"},
        tokens={"normalizer": "synthetic-s08-token"},
        client=transport,
    )
    adapter = C05RecipeRulesAdapter(
        ReceptAssetStore(client),
        principal=PREPARATION,
        signer=signing_key.sign,
        verifier=signing_key.public_key().verify,
        key_id="synthetic-s06-key",
    )
    try:
        first = adapter.ensure_rules_asset()
        second = adapter.ensure_rules_asset()
    finally:
        client.close()
        transport.close()

    assert first == second
    assert first["asset_id"] == "asset-cooking-rules-v2"
    assert first["sha256"] == recipe_normalizer.RULES_V2_BUNDLE_SHA256
    assert {call.url.path.rsplit("/", 1)[-1] for call in calls} == {
        "begin",
        "write-chunk",
        "finalize",
        "pin",
    }
    assert all(call.headers["Authorization"] == "Bearer synthetic-s08-token" for call in calls)
    assert all("principal" not in json.loads(call.content) for call in calls)
