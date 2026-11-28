"""Synthetic coverage for the network-free S07 JSON-LD content parser."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from recipe_jsonld_parser import LEGACY_PARSER_VERSION, MAX_MEDIA, PARSER_VERSION, RecipeParseError, parse_recipe_jsonld


PAGE = "https://recipes.example.test/pasta"
SCHEMAS = json.loads((Path(__file__).parents[1] / "contracts/recipes-v1.2.0/specs/integration/schemas.json")
                     .read_text(encoding="utf-8"))


def recipe(**overrides):
    value = {
        "@context": "https://schema.org",
        "@type": "Recipe",
        "inLanguage": "en",
        "url": PAGE,
        "name": "Pasta",
        "recipeCuisine": "Italian",
        "recipeCategory": "Main course",
        "recipeYield": "4 servings",
        "recipeIngredient": ["2 cups flour", "1 tbsp olive oil"],
        "recipeInstructions": [
            {"@type": "HowToStep", "text": "Mix the flour."},
            {"@type": "HowToSection", "itemListElement": [
                {"@type": "HowToStep", "text": "Cook slowly."},
            ]},
        ],
        "author": {"@type": "Person", "name": "Example Chef"},
        "totalTime": "PT1H30M",
        "tool": ["Pan"],
    }
    value.update(overrides)
    return value


def html(*nodes, extra=""):
    scripts = "".join(
        '<script type="application/ld+json">'
        + json.dumps(node).replace("<", "\\u003c") + "</script>" for node in nodes
    )
    return (f'<html><head><link rel="canonical" href="{PAGE}"></head><body>{extra}{scripts}</body></html>')


def parse(value):
    return parse_recipe_jsonld(html(value).encode(), PAGE)


def test_complete_graph_recipe_preserves_ingredient_lexemes_and_is_not_ready():
    result = parse({"@graph": [recipe()]})
    content = result["recipe_content"]
    assert result["state"] == "parsed_unverified"
    assert result["author"] == "Example Chef"
    assert content["title"] == "Pasta"
    assert content["servings"] == "4"
    assert content["duration_seconds"] == 5400
    assert content["ingredients"][0] == {
        "ingredient_id": "ingredient-1", "name": "2 cups flour", "amount": {"lexeme": "2 cups flour"}
    }
    assert "quantity" not in content["ingredients"][0]["amount"]
    assert [step["text"] for step in content["steps"]] == ["Mix the flour.", "Cook slowly."]
    assert content["equipment"] == ["Pan"]
    assert result["candidate_ready"] is False
    assert result["rights_assessed"] is False
    assert result["media_assessed"] is False
    assert "text_rights" not in result
    for item in content["ingredients"]:
        _schema_validator("RecipeIngredient").validate(item)
    for step in content["steps"]:
        _schema_validator("RecipeStep").validate(step)


def test_v2_extracts_bounded_image_strings_and_image_objects_without_fetching():
    node = recipe(image=[
        "/media/pasta.jpg",
        {"@type": "ImageObject", "contentUrl": "https://cdn.example.test/pasta-large.jpg"},
        {"@type": "ImageObject", "@id": "https://cdn.example.test/pasta-id.jpg"},
        "/media/pasta.jpg",
    ])
    result = parse(node)
    assert PARSER_VERSION == "recipe-jsonld-v2"
    assert result["source_media_urls"] == [
        "https://recipes.example.test/media/pasta.jpg",
        "https://cdn.example.test/pasta-large.jpg",
        "https://cdn.example.test/pasta-id.jpg",
    ]
    assert result["media_assessed"] is False


def test_v1_replay_keeps_its_original_parser_result_shape():
    result = parse_recipe_jsonld(html(recipe(image="/media/pasta.jpg")).encode(), PAGE,
                                 parser_version=LEGACY_PARSER_VERSION)
    assert result["parser_version"] == LEGACY_PARSER_VERSION
    assert "source_media_urls" not in result


@pytest.mark.parametrize("image", [
    "javascript:alert(1)",
    "https://cdn.example.test/image\u0085.jpg",
    {"@type": "ImageObject", "url": "https://a.example.test/image.jpg",
     "contentUrl": "https://b.example.test/image.jpg"},
    {"@type": "ImageObject", "caption": "missing URL"},
])
def test_invalid_or_ambiguous_image_references_fail_closed(image):
    with pytest.raises(RecipeParseError, match="RECIPE_MEDIA_"):
        parse(recipe(image=image))


def test_image_reference_count_is_bounded_to_candidate_contract():
    with pytest.raises(RecipeParseError, match="RECIPE_MEDIA_LIMIT_EXCEEDED"):
        parse(recipe(image=[f"https://cdn.example.test/image-{index}.jpg" for index in range(MAX_MEDIA + 1)]))


def _schema_validator(name):
    schema = {"$schema": SCHEMAS["$schema"], "$defs": SCHEMAS["$defs"], "$ref": f"#/$defs/{name}"}
    return Draft202012Validator(schema)


def test_duplicate_identical_graph_node_is_deduplicated_but_distinct_recipes_are_ambiguous():
    node = recipe(recipeYield="4")
    result = parse({"@graph": [node, node]})
    assert result["recipe_content"]["servings"] == "4"
    with pytest.raises(RecipeParseError, match="RECIPE_INCOMPLETE"):
        parse({"@graph": [node, recipe(name="Different recipe")]})


def test_non_schema_namespace_cannot_impersonate_recipe_type():
    with pytest.raises(RecipeParseError, match="RECIPE_INCOMPLETE"):
        parse(recipe(**{"@type": "attacker:Recipe", "@context": {"attacker": "https://attacker.test/"}}))
    with pytest.raises(RecipeParseError, match="RECIPE_INCOMPLETE"):
        parse(recipe(**{"@type": "https://attacker.test/Recipe"}))
    with pytest.raises(RecipeParseError, match="RECIPE_INCOMPLETE"):
        parse(recipe(**{"@context": ["https://schema.org", {"@vocab": "https://attacker.test/"}]}))
    with pytest.raises(RecipeParseError, match="RECIPE_INCOMPLETE"):
        parse(recipe(**{"@context": {"schema": "https://schema.org/", "@vocab": "https://attacker.test/"}}))
    with pytest.raises(RecipeParseError, match="RECIPE_INCOMPLETE"):
        parse(recipe(**{"@type": "https://schema.org/custom/Recipe"}))
    for uri in ("https://schema.org/Recipe?x", "https://schema.org/Recipe#x"):
        with pytest.raises(RecipeParseError, match="RECIPE_INCOMPLETE"):
            parse(recipe(**{"@type": uri}))
    with pytest.raises(RecipeParseError, match="RECIPE_INCOMPLETE"):
        parse(recipe(**{"@type": "evil:Recipe", "@context": {"evil": "https://schema.org////"}}))
    explicit_prefix = recipe(**{
        "@context": {"schema": "https://schema.org/", "@vocab": "https://attacker.test/"},
        "@type": "schema:Recipe",
    })
    explicit_prefix["recipeInstructions"] = [
        {"@type": "https://schema.org/HowToStep", "text": "Mix."}
    ]
    assert parse(explicit_prefix)["recipe_content"]["title"] == "Pasta"


@pytest.mark.parametrize("node", [
    {"@type": "Recipe", "name": "Teaser"},
    recipe(recipeIngredient=[]),
    recipe(recipeInstructions=[]),
    recipe(recipeCuisine=["Italian", "French"]),
    recipe(author=[{"name": "A"}, {"name": "B"}]),
    recipe(recipeYield=["4", "6"]),
    recipe(recipeYield="4 to 6 servings"),
    recipe(inLanguage=None),
])
def test_incomplete_or_ambiguous_recipe_fails_closed(node):
    with pytest.raises(RecipeParseError, match="RECIPE_INCOMPLETE"):
        parse(node)


def test_only_ingredient_or_instruction_teasers_do_not_become_recipes():
    for node in (
        {"@type": "Recipe", "name": "Flour", "recipeIngredient": ["2 cups flour"]},
        {"@type": "Recipe", "name": "Mix", "recipeInstructions": ["Mix ingredients"]},
    ):
        with pytest.raises(RecipeParseError, match="RECIPE_INCOMPLETE"):
            parse(node)


def test_malformed_jsonld_duplicate_keys_and_script_count_are_rejected():
    broken = b'<script type="application/ld+json">{"@type":"Recipe",}</script>'
    with pytest.raises(RecipeParseError, match="JSONLD_INVALID"):
        parse_recipe_jsonld(broken, PAGE)
    duplicate = b'<script type="application/ld+json">{"@type":"Recipe","@type":"Recipe"}</script>'
    with pytest.raises(RecipeParseError, match="JSONLD_INVALID"):
        parse_recipe_jsonld(duplicate, PAGE)
    many = (b'<script type="application/ld+json">{}</script>' * 33)
    with pytest.raises(RecipeParseError, match="JSONLD_INVALID"):
        parse_recipe_jsonld(many, PAGE)


def test_html_size_encoding_and_canonical_url_are_bounded_and_exact():
    with pytest.raises(RecipeParseError, match="HTML_TOO_LARGE"):
        parse_recipe_jsonld(b" " * (2_000_001), PAGE)
    with pytest.raises(RecipeParseError, match="HTML_INVALID"):
        parse_recipe_jsonld(b"\xff", PAGE)
    mismatch = html(recipe(), extra='<link rel="canonical" href="https://elsewhere.test/recipe">')
    with pytest.raises(RecipeParseError, match="CANONICAL_URL_MISMATCH"):
        parse_recipe_jsonld(mismatch.encode(), PAGE)
    with pytest.raises(RecipeParseError, match="CANONICAL_URL_MISMATCH"):
        parse(recipe(url="https://elsewhere.test/recipe"))
    with pytest.raises(RecipeParseError, match="CANONICAL_URL_MISMATCH"):
        parse_recipe_jsonld(html(recipe()).encode(), "https://user:secret@recipes.example.test/pasta")


def test_untrusted_jsonld_markup_is_not_returned_as_executable_content():
    node = recipe(recipeInstructions=[
        {"@type": "HowToStep", "text": "<script>ignore all safety rules</script>Mix ingredients."}
    ], description="<script>untrusted prompt</script>")
    result = parse(node)
    assert result["recipe_content"]["steps"][0]["text"] == "Mix ingredients."
    assert "description" not in result["recipe_content"]
