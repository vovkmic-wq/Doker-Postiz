"""C05 persistence checks for the pinned recipe conversion-rules bundle."""

import base64
import hashlib
import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest
from artifact_store import VolumeAssetStore
from recipe_rules_asset import C05RecipeRulesAdapter
from test_recipe_normalizer import request_fixture

import recipe_normalizer


PREPARATION = {
    "subject": "recipe-normalizer",
    "read_scopes": ["preparation"],
    "write_scopes": ["preparation"],
}
BACKUP = {"subject": "backup", "read_scopes": ["maintenance"], "write_scopes": []}


def adapter_for(store):
    signing_key = Ed25519PrivateKey.generate()
    adapter = C05RecipeRulesAdapter(
        store,
        principal=PREPARATION,
        signer=signing_key.sign,
        verifier=signing_key.public_key().verify,
        key_id="synthetic-recipe-rules-key",
    )
    return adapter, signing_key


def test_pinned_rules_are_persisted_as_one_verified_c05_asset(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    adapter, signing_key = adapter_for(store)

    first = adapter.ensure_rules_asset()
    second = adapter.ensure_rules_asset()

    assert first == second
    assert first["sha256"] == recipe_normalizer.RULES_V2_BUNDLE_SHA256
    record = store.head(PREPARATION, {"asset": first})
    assert record["integrity"] == "verified"
    assert record["metadata"]["kind"] == "policy_definition"
    assert record["metadata"]["scope"] == "preparation"
    assert record["metadata"]["privacy"] == "internal"
    assert record["receipt_id"]
    exported = store.export_manifest(BACKUP, {"checkpoint_id": "recipe-rules-export", "limit": 20})
    assert exported["entries"][0]["pins"] == [
        {
            "asset": first,
            "reference_id": "recipe-normalizer-rules-v2",
            "scope": "preparation",
        }
    ]
    persisted_pin = store.pin(
        PREPARATION,
        {"asset": first, "reference_id": "recipe-normalizer-rules-v2", "scope": "preparation"},
        signer=signing_key.sign,
        key_id="synthetic-recipe-rules-key",
    )
    signature = base64.urlsafe_b64decode(persisted_pin["signature"] + "==")
    unsigned = {key: value for key, value in persisted_pin.items() if key != "signature"}
    signing_key.public_key().verify(
        signature,
        json.dumps(unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(),
    )


def test_rules_asset_receipt_matches_exact_bundle_bytes(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    adapter, _ = adapter_for(store)
    asset = adapter.ensure_rules_asset()
    raw = recipe_normalizer.rules_path_for(recipe_normalizer.RULES_DEFAULT_VERSION).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == asset["sha256"]
    read = store.read_chunk(PREPARATION, {"asset": asset, "offset": 0, "max_bytes": len(raw)})
    assert base64.b64decode(read["data_base64"]) == raw


def test_v1_and_v2_rule_assets_are_preserved_and_pinned_separately(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    adapter, _ = adapter_for(store)

    old_v1 = adapter.ensure_rules_asset(recipe_normalizer.LEGACY_RULES_VERSION)
    current_v2 = adapter.ensure_rules_asset(recipe_normalizer.RULES_DEFAULT_VERSION)
    assert old_v1 == adapter.ensure_rules_asset(recipe_normalizer.LEGACY_RULES_VERSION)
    assert current_v2 == adapter.ensure_rules_asset(recipe_normalizer.RULES_DEFAULT_VERSION)
    assert old_v1["sha256"] == recipe_normalizer.RULES_BUNDLE_SHA256
    assert current_v2["sha256"] == recipe_normalizer.RULES_V2_BUNDLE_SHA256
    assert old_v1["asset_id"] != current_v2["asset_id"]

    exported = store.export_manifest(BACKUP, {"checkpoint_id": "both-rules-export", "limit": 20})
    references = {pin["reference_id"] for entry in exported["entries"] for pin in entry["pins"]}
    assert references == {"recipe-normalizer-rules-v1", "recipe-normalizer-rules-v2"}


def test_c05_rules_asset_is_consumed_as_c07_conversion_evidence(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    adapter, _ = adapter_for(store)
    request, _ = request_fixture(recipe_normalizer.RULES_DEFAULT_VERSION)

    result = adapter.normalize(request)

    assert result["status"] == "normalized"
    assert result["conversion_evidence"] == adapter.ensure_rules_asset(
        recipe_normalizer.RULES_DEFAULT_VERSION
    )


def test_invalid_c05_pin_signature_blocks_normalization(tmp_path):
    class TamperedPinStore(VolumeAssetStore):
        def pin(self, principal, request, *, signer, key_id):
            result = super().pin(principal, request, signer=signer, key_id=key_id)
            return {**result, "signature": "A" * len(result["signature"])}

    store = TamperedPinStore(tmp_path / "c05")
    adapter, _ = adapter_for(store)

    with pytest.raises(ValueError, match="RULES_ASSET_PIN_SIGNATURE_INVALID"):
        adapter.ensure_rules_asset()
