"""Contract checks for an explicitly unverified S07 candidate preview."""

import hashlib
from hashlib import sha256
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
import pytest

from recipe_candidate_preview import (
    MAX_EXTRACTION_BYTES,
    MAX_TERMS_BYTES,
    build_unverified_candidate_preview,
)
from recipe_jsonld_parser import parse_recipe_jsonld
from recipe_source_rights import evidence_statement, review_source_rights


ROOT = Path(__file__).parents[1]
SCHEMAS = json.loads((ROOT / "contracts/recipes-v1.2.0/specs/integration/schemas.json")
                     .read_text(encoding="utf-8"))
PREP = json.loads((ROOT / "contracts/recipes-v1.2.0/specs/integration/preparation.json")
                  .read_text(encoding="utf-8"))
COMBINED = {**SCHEMAS, "$defs": {**SCHEMAS["$defs"], **PREP["schemas"]}}
VALIDATOR = Draft202012Validator(
    {"$schema": SCHEMAS["$schema"], "$defs": COMBINED["$defs"], "$ref": "#/$defs/PrepCollectedCandidate"},
    format_checker=FormatChecker(),
)
PAGE = "https://recipes.example.test/pasta"
HTML = (
    '<html><head><link rel="canonical" href="' + PAGE + '"></head><body>'
    '<script type="application/ld+json">'
    '{"@context":"https://schema.org","@type":"Recipe","inLanguage":"en",'
    '"url":"' + PAGE + '","name":"Pasta","recipeCuisine":"Italian",'
    '"recipeCategory":"Main course","recipeYield":"4 servings",'
    '"recipeIngredient":["2 cups flour"],"recipeInstructions":["Mix and bake."],'
    '"author":{"@type":"Person","name":"Example Chef"}}'
    '</script></body></html>'
).encode()
TERMS = b"synthetic unreviewed terms snapshot"


def asset_ref(name, content):
    return {"asset_id": name, "revision": 1, "sha256": sha256(content).hexdigest()}


def build(original_bytes=HTML):
    parsed = parse_recipe_jsonld(original_bytes, PAGE)
    extraction = json.dumps(parsed, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return build_unverified_candidate_preview(
        parsed,
        source_id="fixture-recipes",
        source_url=PAGE,
        fetched_at="2026-11-28T10:00:00Z",
        original_ref=asset_ref("raw-original", original_bytes),
        original_bytes=original_bytes,
        extraction_ref=asset_ref("raw-extraction", extraction),
        extraction_bytes=extraction,
        terms_ref=asset_ref("raw-terms", TERMS),
        terms_bytes=TERMS,
    )


def test_preview_candidate_validates_c02_but_stays_blocked():
    result = build()
    VALIDATOR.validate(result["candidate"])
    candidate = result["candidate"]
    assert result["state"] == "candidate_unverified"
    assert result["candidate_ready"] is False
    assert result["rights_assessed"] is False
    assert result["media_assessed"] is False
    assert result["c05_receipts_verified"] is False
    assert result["source_policy_verified"] is False
    assert result["cursor_committed"] is False
    assert candidate["text_rights"]["decision"] == "unverified"
    assert candidate["text_rights"]["scope"] == []
    assert candidate["recipe"]["media"] == []
    assert candidate["media"] == []
    assert candidate["recipe"]["source"]["rights_evidence"] == []
    assert "candidate_ready" not in candidate


def test_source_images_remain_unverified_refs_outside_recipe_media_and_rights_gate():
    html_with_image = HTML.replace(
        b'"author":', b'"image":["/images/pasta.jpg",{"@type":"ImageObject",'
        b'"contentUrl":"https://cdn.example.test/pasta.jpg"}],"author":',
    )
    result = build(html_with_image)
    candidate = result["candidate"]
    VALIDATOR.validate(candidate)
    assert candidate["recipe"]["media"] == []
    assert [item["url"] for item in candidate["media"]] == [
        "https://recipes.example.test/images/pasta.jpg",
        "https://cdn.example.test/pasta.jpg",
    ]
    assert all(item["observed_in_original"] is True for item in candidate["media"])
    assert all(item["rights"] == {
        "decision": "unverified", "subject": "photo", "scope": [], "terms": candidate["recipe"]["source"]["terms"],
        "restrictions": ["RIGHTS_REVIEW_REQUIRED"],
    } for item in candidate["media"])
    assert result["media_assessed"] is False and result["candidate_ready"] is False

    class NoRightsStore:
        def head(self, *_args, **_kwargs):
            raise AssertionError("unverified source images must not read or validate rights evidence")

        def read_chunk(self, *_args, **_kwargs):
            raise AssertionError("unverified source images must not read or validate rights evidence")

    profile = json.loads((ROOT / "profiles/examples/recipes.json").read_bytes())
    profile["sources"] = [{
        "source_id": "fixture-recipes", "kind": "rss", "enabled": False,
        "url": "https://recipes.example.test/rss",
        "rights": {"status": "verified", "basis": "synthetic only", "evidence_hashes": ["0" * 64],
                   "allowed_uses": ["full_translation", "image"]},
        "collector": {"max_items_per_run": 10, "language_hint": "en", "full_text": True},
    }]
    current_terms = {"text": sha256(TERMS).hexdigest()}
    current_terms.update({item["media_id"]: sha256(TERMS).hexdigest() for item in candidate["media"]})
    assessment = review_source_rights(profile, candidate, current_terms, NoRightsStore())
    assert assessment["publishable"] is False
    assert assessment["items"]["text"]["decision"] == "use_requires_review"
    assert all(assessment["items"][item["media_id"]]["decision"] == "use_requires_review"
               for item in candidate["media"])


def test_jsonld_image_reference_is_bound_to_synthetic_c05_rights_evidence():
    """The parsed image URL can pass evidence review only with exact archived proof."""
    import base64

    html = HTML.replace(b'"author":', b'"image":"https://cdn.example.test/pasta.jpg","author":')
    candidate = build(html)["candidate"]
    photo = candidate["media"][0]
    original = candidate["recipe"]["source"]["original"]
    terms_bytes = b"synthetic image licence terms"
    terms_ref = asset_ref("synthetic-image-terms", terms_bytes)
    rights = {
        "decision": "verified", "subject": "photo", "scope": ["reproduce"],
        "rights_holder": "Synthetic fixture author", "attribution": "Synthetic fixture author",
        "terms": terms_ref, "license_url": "https://recipes.example.test/terms",
        "restrictions": [],
    }
    proof_bytes = evidence_statement(
        original, candidate["source_url"], photo["media_id"], photo["url"], rights,
        observed_in_original=photo["observed_in_original"],
    )
    proof_ref = asset_ref("synthetic-image-proof", proof_bytes)
    rights["proof"] = proof_ref
    photo["rights"] = rights
    profile = json.loads((ROOT / "profiles/examples/recipes.json").read_bytes())
    profile["sources"] = [{
        "source_id": "fixture-recipes", "kind": "rss", "enabled": False,
        "url": "https://recipes.example.test/rss",
        "rights": {"status": "verified", "basis": "synthetic fixture",
                   "evidence_hashes": [proof_ref["sha256"]], "allowed_uses": ["image"]},
        "collector": {"max_items_per_run": 10, "language_hint": "en", "full_text": True},
    }]

    class SyntheticC05:
        def __init__(self, objects=None):
            self.objects = objects or {
                terms_ref["asset_id"]: terms_bytes,
                proof_ref["asset_id"]: proof_bytes,
            }

        def head(self, _principal, request):
            ref = request["asset"]
            data = self.objects.get(ref["asset_id"])
            if data is None or hashlib.sha256(data).hexdigest() != ref["sha256"]:
                return {"asset": ref, "integrity": "missing", "byte_length": 0}
            return {"asset": ref, "integrity": "verified", "byte_length": len(data)}

        def read_chunk(self, _principal, request):
            ref = request["asset"]
            data = self.objects[ref["asset_id"]]
            offset, length = request["offset"], request["max_bytes"]
            raw = data[offset:offset + length]
            return {"asset": ref, "offset": offset, "byte_length": len(raw),
                    "total_bytes": len(data), "sha256": hashlib.sha256(raw).hexdigest(),
                    "data_base64": base64.b64encode(raw).decode("ascii"),
                    "eof": offset + len(raw) >= len(data)}

    current = {photo["media_id"]: terms_ref["sha256"], "text": sha256(TERMS).hexdigest()}
    reviewed = review_source_rights(profile, candidate, current, SyntheticC05())
    assert reviewed["items"][photo["media_id"]] == {"subject": "photo", "decision": "evidence_checked"}
    assert reviewed["publishable"] is False
    assert candidate["recipe"]["media"] == []

    # Each binding is exact: the source URL, current licence digest, proof digest,
    # and the parser's observed-in-original flag all participate in the decision.
    candidate["media"][0]["url"] = "https://cdn.example.test/other.jpg"
    assert review_source_rights(profile, candidate, current, SyntheticC05())["items"][photo["media_id"]][
        "decision"] == "evidence_mismatch"
    candidate["media"][0]["url"] = "https://cdn.example.test/pasta.jpg"
    current[photo["media_id"]] = "f" * 64
    assert review_source_rights(profile, candidate, current, SyntheticC05())["items"][photo["media_id"]][
        "decision"] == "terms_unconfirmed"
    current[photo["media_id"]] = terms_ref["sha256"]
    candidate["media"][0]["rights"]["proof"] = asset_ref("wrong-proof", b"tampered proof")
    assert review_source_rights(profile, candidate, current, SyntheticC05())["items"][photo["media_id"]][
        "decision"] == "evidence_mismatch"
    candidate["media"][0]["rights"]["proof"] = proof_ref
    corrupt_proof = {terms_ref["asset_id"]: terms_bytes, proof_ref["asset_id"]: b"tampered proof bytes"}
    assert review_source_rights(profile, candidate, current, SyntheticC05(corrupt_proof))["items"][
        photo["media_id"]]["decision"] == "evidence_mismatch"
    corrupt_terms = {terms_ref["asset_id"]: b"tampered terms bytes", proof_ref["asset_id"]: proof_bytes}
    assert review_source_rights(profile, candidate, current, SyntheticC05(corrupt_terms))["items"][
        photo["media_id"]]["decision"] == "evidence_mismatch"
    candidate["media"][0]["observed_in_original"] = False
    assert review_source_rights(profile, candidate, current, SyntheticC05())["items"][photo["media_id"]][
        "decision"] == "original_subject_mismatch"


def test_preview_ids_and_hashes_are_deterministic_and_bound_to_content():
    first = build()["candidate"]
    again = build()["candidate"]
    assert first == again
    assert first["recipe"]["recipe_id"].startswith("recipe-")
    assert first["source_identity_hash"] == sha256(
        json.dumps({"source_id": "fixture-recipes", "source_url": PAGE, "canonical_url": PAGE},
                   ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    assert len(first["content_hash"]) == len(first["recipe_dedup_hash"]) == 64


@pytest.mark.parametrize("field", ["original_bytes", "extraction_bytes", "terms_bytes"])
def test_mismatched_asset_bytes_never_become_candidate(field):
    parsed = parse_recipe_jsonld(HTML, PAGE)
    extraction = json.dumps(parsed, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    values = {
        "source_id": "fixture-recipes",
        "source_url": PAGE,
        "fetched_at": "2026-11-28T10:00:00Z",
        "original_ref": asset_ref("raw-original", HTML),
        "original_bytes": HTML,
        "extraction_ref": asset_ref("raw-extraction", extraction),
        "extraction_bytes": extraction,
        "terms_ref": asset_ref("raw-terms", TERMS),
        "terms_bytes": TERMS,
    }
    values[field] = b"changed bytes"
    with pytest.raises(ValueError, match="HASH_MISMATCH"):
        build_unverified_candidate_preview(parsed, **values)


def test_preview_rejects_asserted_rights_or_ready_parser_output():
    parsed = parse_recipe_jsonld(HTML, PAGE)
    extraction = json.dumps(parsed, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    values = {
        "source_id": "fixture-recipes", "source_url": PAGE, "fetched_at": "2026-11-28T10:00:00Z",
        "original_ref": asset_ref("raw-original", HTML), "original_bytes": HTML,
        "extraction_ref": asset_ref("raw-extraction", extraction), "extraction_bytes": extraction,
        "terms_ref": asset_ref("raw-terms", TERMS), "terms_bytes": TERMS,
    }
    with pytest.raises(ValueError, match="PARSER_RESULT_INVALID"):
        build_unverified_candidate_preview({**parsed, "rights_assessed": True}, **values)
    with pytest.raises(ValueError, match="PARSER_RESULT_INVALID"):
        build_unverified_candidate_preview({**parsed, "candidate_ready": True}, **values)
    with pytest.raises(ValueError, match="URL_INVALID"):
        build_unverified_candidate_preview(parsed, **{**values, "source_url": "https://user@host.test/path"})
    with pytest.raises(ValueError, match="SOURCE_URL_MISMATCH"):
        build_unverified_candidate_preview(parsed, **{**values, "source_url": "https://other.test/pasta"})


def test_preview_replays_original_and_requires_supported_parser_version():
    result = parse_recipe_jsonld(HTML, PAGE)
    extraction = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    values = {
        "source_id": "fixture-recipes", "source_url": PAGE, "fetched_at": "2026-11-28T10:00:00Z",
        "original_ref": asset_ref("raw-original", HTML), "original_bytes": HTML,
        "extraction_ref": asset_ref("raw-extraction", extraction), "extraction_bytes": extraction,
        "terms_ref": asset_ref("raw-terms", TERMS), "terms_bytes": TERMS,
    }
    changed_html = HTML.replace(b'"name":"Pasta"', b'"name":"Different pasta"')
    with pytest.raises(ValueError, match="ORIGINAL_EXTRACTION_MISMATCH"):
        build_unverified_candidate_preview(
            result,
            **{**values, "original_ref": asset_ref("other-original", changed_html), "original_bytes": changed_html},
        )
    with pytest.raises(ValueError, match="PARSER_RESULT_INVALID"):
        build_unverified_candidate_preview({**result, "parser_version": "recipe-jsonld-v0"}, **values)


def test_preview_rejects_invalid_nested_candidate_fields():
    result = parse_recipe_jsonld(HTML, PAGE)
    result["recipe_content"]["steps"][0]["position"] = 5
    extraction = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    values = {
        "source_id": "fixture-recipes", "source_url": PAGE, "fetched_at": "2026-11-28T10:00:00Z",
        "original_ref": asset_ref("raw-original", HTML), "original_bytes": HTML,
        "extraction_ref": asset_ref("raw-extraction", extraction), "extraction_bytes": extraction,
        "terms_ref": asset_ref("raw-terms", TERMS), "terms_bytes": TERMS,
    }
    with pytest.raises(ValueError, match="CONTENT_INVALID"):
        build_unverified_candidate_preview(result, **values)


@pytest.mark.parametrize(("field", "limit", "error"), [
    ("extraction", MAX_EXTRACTION_BYTES, "EXTRACTION_TOO_LARGE"),
    ("terms", MAX_TERMS_BYTES, "TERMS_TOO_LARGE"),
])
def test_preview_rejects_large_artifact_bytes_before_parsing(field, limit, error):
    result = parse_recipe_jsonld(HTML, PAGE)
    extraction = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    large = b"x" * (limit + 1)
    values = {
        "source_id": "fixture-recipes", "source_url": PAGE, "fetched_at": "2026-11-28T10:00:00Z",
        "original_ref": asset_ref("raw-original", HTML), "original_bytes": HTML,
        "extraction_ref": asset_ref("raw-extraction", extraction), "extraction_bytes": extraction,
        "terms_ref": asset_ref("raw-terms", TERMS), "terms_bytes": TERMS,
    }
    values[field + "_ref"] = asset_ref("raw-large", large)
    values[field + "_bytes"] = large
    with pytest.raises(ValueError, match=error):
        build_unverified_candidate_preview(result, **values)
