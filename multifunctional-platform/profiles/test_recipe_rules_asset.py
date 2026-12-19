"""C05 persistence checks for the pinned recipe conversion-rules bundle."""

import base64
import hashlib
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest
from artifact_store import VolumeAssetStore
import recipe_rules_asset
from recipe_rules_asset import C05RecipeRulesAdapter
from test_recipe_normalizer import request_fixture, update_recipe_revision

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


def seed_source_asset(store, content: bytes, *, media_type="text/plain", kind="source_original", rights_evidence=()):
    digest = hashlib.sha256(content).hexdigest()
    operation_id = "synthetic-recipe-source-" + digest[:24]
    begun = store.begin(
        PREPARATION,
        {
            "mode": "create",
            "operation_id": operation_id,
            "trace_id": "synthetic-recipe-source-trace-" + digest[:16],
            "spec": {
                "byte_length": len(content),
                "media_type": media_type,
                "sha256": digest,
                "metadata": {
                    "kind": kind,
                    "scope": "preparation",
                    "privacy": "internal",
                    "rights_evidence": list(rights_evidence),
                },
            },
        },
    )
    upload = begun["upload"]
    store.write_chunk(
        PREPARATION,
        {
            "upload_id": upload["upload_id"],
            "offset": 0,
            "byte_length": len(content),
            "sha256": digest,
            "data_base64": base64.b64encode(content).decode("ascii"),
        },
    )
    record = store.finalize(
        PREPARATION,
        {"upload_id": upload["upload_id"], "operation_id": operation_id},
    )
    return record["asset"]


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


def test_c07_normalize_composes_portion_scale_with_one_revision(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    adapter, _ = adapter_for(store)
    request, _ = request_fixture(recipe_normalizer.RULES_DEFAULT_VERSION)
    source_ref = seed_source_asset(store, b"synthetic portion-scale source")
    request["original_asset"] = source_ref
    request["original"]["source"]["original"] = source_ref
    request["original"]["servings"] = "2"
    request["original"]["ingredients"][0]["amount"] = {
        "quantity": "100", "unit": "g", "lexeme": "100 g"
    }
    update_recipe_revision(request)
    request["target_servings"] = "4"

    result = adapter.normalize(request)

    assert result["status"] == "normalized"
    assert result["recipe"]["revision"] == request["original"]["revision"] + 1
    assert result["recipe"]["servings"] == "4"
    assert result["recipe"]["ingredients"][0]["amount"]["quantity"] == "200"
    assert result["conversion_map"][0]["field"] == "/servings"
    assert result["conversion_map"][0]["factor_ratio"] == {
        "numerator": "4", "denominator": "2"
    }


def test_c07_portion_scale_editor_gate_does_not_return_partial_recipe(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    adapter, _ = adapter_for(store)
    request, _ = request_fixture(recipe_normalizer.RULES_DEFAULT_VERSION)
    source_ref = seed_source_asset(store, b"synthetic unstructured source")
    request["original_asset"] = source_ref
    request["original"]["source"]["original"] = source_ref
    update_recipe_revision(request)
    request["target_servings"] = "0"

    result = adapter.normalize(request)

    assert result["status"] == "editor_required"
    assert result["original_revision"] == request["original_revision"]
    assert result["issues"][0]["code"] == "SERVINGS_NOT_SCALABLE"


def test_c07_result_is_persisted_exactly_and_replay_recovers_same_asset(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    adapter, _ = adapter_for(store)
    request, _ = request_fixture(recipe_normalizer.RULES_DEFAULT_VERSION)
    source_ref = seed_source_asset(store, b"synthetic source recipe")
    request["original_asset"] = source_ref
    request["original"]["source"]["original"] = source_ref
    update_recipe_revision(request)

    first = adapter.normalize_and_persist(request)
    second = adapter.normalize_and_persist(request)

    assert first == second
    assert (
        first["input_sha256"] == hashlib.sha256(recipe_normalizer._canonical(request)).hexdigest()
    )
    assert (
        first["normalizer_sha256"]
        == hashlib.sha256(Path(recipe_normalizer.__file__).read_bytes()).hexdigest()
    )
    assert (
        first["adapter_sha256"]
        == hashlib.sha256(Path(recipe_rules_asset.__file__).read_bytes()).hexdigest()
    )
    record = store.head(PREPARATION, {"asset": first["asset"]})
    assert record["integrity"] == "verified"
    assert record["metadata"]["kind"] == "conversion_map"
    assert record["metadata"]["rights_evidence"] == [request["original_asset"]]
    exported = store.export_manifest(BACKUP, {"checkpoint_id": "result-map-retention", "limit": 20})
    result_entry = next(
        entry for entry in exported["entries"] if entry["record"]["asset"] == first["asset"]
    )
    assert result_entry["pins"] == [
        {
            "asset": first["asset"],
            "reference_id": "recipe-normalization-result-"
            + hashlib.sha256(
                recipe_normalizer._canonical(
                    {
                        "input_sha256": first["input_sha256"],
                        "normalizer_sha256": first["normalizer_sha256"],
                        "adapter_sha256": first["adapter_sha256"],
                    }
                )
            ).hexdigest(),
            "scope": "preparation",
        }
    ]
    read = store.read_chunk(
        PREPARATION,
        {"asset": first["asset"], "offset": 0, "max_bytes": record["byte_length"]},
    )
    raw = base64.b64decode(read["data_base64"])
    assert json.loads(raw) == first["result"]["conversion_map"]
    assert raw.endswith(b"\n")
    assert hashlib.sha256(raw).hexdigest() == first["asset"]["sha256"]


def test_editor_required_output_is_durable_with_its_c05_pin(tmp_path):
    store = VolumeAssetStore(tmp_path / "c05")
    adapter, _ = adapter_for(store)
    request, _ = request_fixture(recipe_normalizer.RULES_DEFAULT_VERSION)
    source_ref = seed_source_asset(store, b"synthetic ambiguous recipe")
    request["original_asset"] = source_ref
    request["original"]["source"]["original"] = source_ref
    request["original"]["ingredients"][0]["amount"] = {
        "quantity": "1",
        "unit": "cup",
        "lexeme": "1 cup",
    }
    update_recipe_revision(request)

    saved = adapter.normalize_and_persist(request)

    assert saved["result"]["status"] == "editor_required"
    assert saved["asset"] is None
    assert len(saved["asset_pin_receipts"]) == 2
    record = store.head(PREPARATION, {"asset": saved["result_asset"]})
    assert record["integrity"] == "verified"
    assert record["metadata"]["kind"] == "quality_evidence"
    read = store.read_chunk(
        PREPARATION,
        {"asset": saved["result_asset"], "offset": 0, "max_bytes": record["byte_length"]},
    )
    raw = base64.b64decode(read["data_base64"])
    assert json.loads(raw) == saved["result"]
    assert hashlib.sha256(raw).hexdigest() == saved["result_asset"]["sha256"]


def test_invalid_c05_pin_signature_blocks_normalization(tmp_path):
    class TamperedPinStore(VolumeAssetStore):
        def pin(self, principal, request, *, signer, key_id):
            result = super().pin(principal, request, signer=signer, key_id=key_id)
            return {**result, "signature": "A" * len(result["signature"])}

    store = TamperedPinStore(tmp_path / "c05")
    adapter, _ = adapter_for(store)

    with pytest.raises(ValueError, match="RULES_ASSET_PIN_SIGNATURE_INVALID"):
        adapter.ensure_rules_asset()
