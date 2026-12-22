import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("kind,host", [("telegram", "t.me"), ("max", "max.ru")])
def test_manual_news_registry(kind, host):
    schema = json.loads((ROOT / "schemas/sources.schema.json").read_bytes())
    validator = Draft202012Validator(schema)
    registry = json.loads((ROOT / "config/sources.example.json").read_bytes())
    source = registry["sources"][0]
    validator.validate(registry)
    source["rights"]["fact_use"] = {
        "contract": "facts-v1",
        "automatic_read": True,
        "ai_processing": False,
        "original_report": False,
        "evidence_ref": "sha256:" + "a" * 64,
    }
    assert not validator.is_valid(registry)
    source.update(
        type=kind,
        endpoint=f"https://{host}/example",
        external_chat_id="-123",
        collection_mode="manual",
    )
    validator.validate(registry)
    for field, value in [
        ("access_ref", "private"),
        ("full_text", True),
        ("collection_mode", "scheduled"),
        ("external_chat_id", None),
        ("endpoint", f"https://{host}:8080/example"),
        ("endpoint", "https://max.ru/example" if kind == "telegram" else "https://t.me/example"),
    ]:
        old = source[field]
        source[field] = value
        assert not validator.is_valid(registry), field
        source[field] = old
    rights = source["rights"]
    for field in ("allow_media", "allow_full_repost"):
        rights[field] = True
        assert not validator.is_valid(registry)
        rights[field] = False
    facts = rights.pop("fact_use")
    assert not validator.is_valid(registry)
    rights["fact_use"] = dict(facts, evidence_ref="missing")
    assert not validator.is_valid(registry)
