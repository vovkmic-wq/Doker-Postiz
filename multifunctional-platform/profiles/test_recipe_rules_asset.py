"""C05 persistence checks for the pinned recipe conversion-rules bundle."""

import hashlib

from artifact_store import VolumeAssetStore
from recipe_rules_asset import C05RecipeRulesAdapter
from test_recipe_normalizer import request_fixture

import recipe_normalizer


PREPARATION = {
    "subject": "recipe-normalizer",
    "read_scopes": ["preparation"],
    "write_scopes": ["preparation"],
}


def test_pinned_rules_are_persisted_as_one_verified_c05_asset(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    adapter = C05RecipeRulesAdapter(store, principal=PREPARATION)

    first = adapter.ensure_rules_asset()
    second = adapter.ensure_rules_asset()

    assert first == second
    assert first["sha256"] == recipe_normalizer.RULES_BUNDLE_SHA256
    record = store.head(PREPARATION, {"asset": first})
    assert record["integrity"] == "verified"
    assert record["metadata"]["kind"] == "policy_definition"
    assert record["metadata"]["scope"] == "preparation"
    assert record["metadata"]["privacy"] == "internal"
    assert record["receipt_id"]


def test_rules_asset_receipt_matches_exact_bundle_bytes(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    asset = C05RecipeRulesAdapter(store, principal=PREPARATION).ensure_rules_asset()
    raw = recipe_normalizer.RULES_PATH.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == asset["sha256"]
    read = store.read_chunk(PREPARATION, {"asset": asset, "offset": 0, "max_bytes": len(raw)})
    import base64

    assert base64.b64decode(read["data_base64"]) == raw


def test_c05_rules_asset_is_consumed_as_c07_conversion_evidence(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    adapter = C05RecipeRulesAdapter(store, principal=PREPARATION)
    request, _ = request_fixture()

    result = adapter.normalize(request)

    assert result["status"] == "normalized"
    assert result["conversion_evidence"] == adapter.ensure_rules_asset()
