"""Offline C07/C05 smoke test for the pinned 0.15.28 normalizer image."""

from __future__ import annotations

import hashlib
import importlib.metadata
import pathlib
import tempfile

import max_postiz_agent
import recipe_normalizer
from artifact_store import VolumeAssetStore
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from recipe_rules_asset import C05RecipeRulesAdapter
from recipe_task_contract import validate_c07_result


def portion_request(source_asset: dict) -> dict:
    bundle, _, units_sha, rounding_sha = recipe_normalizer._load_rules(
        recipe_normalizer.RULES_DEFAULT_VERSION
    )
    rules = {
        "unit_standard": {
            "version": bundle["unit_standard"]["version"],
            "sha256": units_sha,
        },
        "rounding_rules": {
            "version": bundle["rounding"]["version"],
            "sha256": rounding_sha,
        },
        "fraction_locale": "en-US",
        "decimal_scale": 2,
        "rounding": "half_up",
    }
    recipe = {
        "recipe_id": "recipe-e5-smoke",
        "revision": 1,
        "language": "en",
        "title": "Rice",
        "cuisine": "test",
        "category": "main",
        "servings": "2",
        "ingredients": [
            {
                "ingredient_id": "rice",
                "name": "rice",
                "amount": {"quantity": "100", "unit": "g", "lexeme": "100 g"},
            },
            {
                "ingredient_id": "water",
                "name": "water",
                "amount": {"quantity": "200", "unit": "ml", "lexeme": "200 ml"},
            },
        ],
        "steps": [{"step_id": "cook", "position": 1, "text": "Cook the rice."}],
        "equipment": [],
        "source": {
            "source_id": "fixture",
            "url": "https://example.invalid/recipe",
            "original": source_asset,
            "fetched_at": "2026-11-26T00:00:00Z",
            "extractor_version": "fixture-v1",
            "rights_evidence": [],
        },
        "media": [],
    }
    original_revision = {
        "recipe_id": recipe["recipe_id"],
        "revision": recipe["revision"],
        "sha256": hashlib.sha256(recipe_normalizer._canonical(recipe)).hexdigest(),
    }
    return {
        "original": recipe,
        "original_revision": original_revision,
        "original_asset": source_asset,
        "rules": rules,
        "target_servings": "4",
    }


def main() -> None:
    assert max_postiz_agent.__version__ == "0.15.28"
    assert importlib.metadata.version("max-postiz-agent") == "0.15.28"

    source_asset = {
        "asset_id": "synthetic-source",
        "revision": 1,
        "sha256": "a" * 64,
    }
    request = portion_request(source_asset)
    signing_key = Ed25519PrivateKey.generate()
    with tempfile.TemporaryDirectory(prefix="e5-c05-") as root:
        store = VolumeAssetStore(pathlib.Path(root) / "c05")
        adapter = C05RecipeRulesAdapter(
            store,
            principal={
                "subject": "preparation",
                "read_scopes": ["preparation"],
                "write_scopes": ["preparation"],
            },
            signer=signing_key.sign,
            verifier=signing_key.public_key().verify,
            key_id="synthetic-key",
        )
        result = validate_c07_result(adapter.normalize(request))

    assert result["status"] == "normalized"
    assert result["recipe"]["revision"] == request["original_revision"]["revision"] + 1
    assert result["recipe"]["servings"] == "4"
    assert result["recipe"]["ingredients"][0]["amount"]["quantity"] == "200"
    assert result["conversion_map"][0]["field"] == "/servings"
    assert result["conversion_map"][0]["factor_ratio"] == {
        "numerator": "4",
        "denominator": "2",
    }
    print("package=0.15.28 C07_C05=passed revision=2 servings=4 serving_map=exact")


if __name__ == "__main__":
    main()
