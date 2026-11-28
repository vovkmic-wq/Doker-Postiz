"""Contract checks for an explicitly unverified S07 candidate preview."""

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
from recipe_source_rights import review_source_rights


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
