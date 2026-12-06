"""Regressions for independent native profile evidence checks."""

import base64
import hashlib
import io
from types import SimpleNamespace

from PIL import Image
import pytest

from media_candidate_gate import verify_image_bytes
from soak_c05_reader import read_asset
from soak_finance_projection import bulletin
import soak_recipe_projection as recipe_projection
from soak_recipe_projection import render
from soak_verify_trend_media import replay_qa


def test_media_replay_rejects_replaced_c05_bytes_and_replaced_qa():
    data = io.BytesIO()
    Image.new("RGB",(13,17),(20,30,40)).save(data,"PNG")
    raw = data.getvalue()
    ref = {"asset_id":"asset-synthetic","revision":1,"sha256":hashlib.sha256(raw).hexdigest()}
    head = {"asset":ref,"media_type":"image/png","integrity":"verified","byte_length":len(raw)}
    class TestStore:
        body = raw
        def head(self, principal, request):
            return head
        def read_chunk(self, principal, request):
            return {**request,"data_base64":base64.b64encode(self.body).decode()}
    store = TestStore()
    assert read_asset(store,ref,1024) == (head,raw)
    saved = {"kind":"image",**verify_image_bytes({**ref,"width":13,"height":17,
                                                "media_type":"image/png","byte_length":len(raw)},raw)}
    replay_qa(head, raw, saved)
    saved["receipt"]["width"] = 14
    with pytest.raises(ValueError,match="QA_RECEIPT_MISMATCH"):
        replay_qa(head,raw,saved)
    store.body = bytes(len(raw))
    with pytest.raises(ValueError,match="C05_DIGEST_MISMATCH"):
        read_asset(store,ref,1024)


def test_rendered_material_binds_archival_event_and_ingredient_quantities():
    assert bulletin({"title":"Фонд","url":"https://example.invalid/item"}, {"body":"Архив: 20"}) == (
        "Фонд\nhttps://example.invalid/item\n\nАрхив: 20")
    recipe = {"title":"Рис","servings":"2","ingredients":[{"name":"Рис","amount":{"quantity":"25","unit":"g"}}],
              "steps":[{"position":1,"text":"Варить","duration_seconds":60}],"source":{"url":"https://example.invalid/r"}}
    assert render(recipe) == "Рис\nПорций: 2\nРис 25 g\n1. Варить (60 с)\nhttps://example.invalid/r"


def test_recipe_projection_returns_verified_refs_outside_the_published_proof(monkeypatch, tmp_path):
    import json

    source = {"source_id": "feed-00", "url": "https://example.invalid/recipe"}
    original = {"source": source, "recipe_id": "recipe-00", "language": "en", "media": []}
    target = {**original, "language": "ru"}
    grant = {**source, "rights": {"license_url": "https://example.invalid/terms"}}
    config = {"profile": "recipes", "instance_id": "test", "sources": [grant]}
    terms = {"asset_id": "terms", "revision": 1, "sha256": "a" * 64}
    proof = {**terms, "asset_id": "proof", "sha256": "b" * 64}
    conversion = {**terms, "asset_id": "conversion", "sha256": "c" * 64}
    report = {**terms, "asset_id": "report", "sha256": "d" * 64}
    candidate = {"recipe": original, "media": [], "original": proof,
                 "text_rights": {"terms": terms, "proof": proof}}
    path = tmp_path / "candidate.json"
    path.write_text(json.dumps(candidate), encoding="utf-8")
    events = SimpleNamespace(execute=lambda *_: SimpleNamespace(fetchall=lambda: [(0, terms["sha256"], "entry")]))
    monkeypatch.setattr(recipe_projection, "normalized", lambda *_: (original, "snapshot", "command", original, conversion))
    monkeypatch.setattr(recipe_projection, "reviewed_translation", lambda *_, **kw: (target, "translation", "review", report))
    monkeypatch.setattr(recipe_projection, "read_asset", lambda *_: None)
    monkeypatch.setattr(recipe_projection, "check_window", lambda *_: None)
    monkeypatch.setattr(recipe_projection, "review_source_rights", lambda *_: {"items": {"text": {"decision": "evidence_checked"}}})

    args = (None, events, None, {"config": config, "revision": 1})
    kwargs = {"workflow_id": "workflow", "observation_id": "observation", "candidate_path": path,
              "instance": "test", "epoch": 0}
    result, refs = recipe_projection.project_recipe_with_evidence(*args, **kwargs)

    assert result == recipe_projection.project_recipe(*args, **kwargs)
    assert result == (target, grant, "entry", 0, {
        "instance": "test", "revision": 1, "workflow": "workflow", "observation": "observation",
        "snapshot": "snapshot", "command": "command", "candidate": recipe_projection.digest(candidate),
        "terms": terms["sha256"], "translation": "translation", "review": "review",
    })
    assert refs == {"text_terms": terms, "text_proof": proof, "conversion_map": conversion, "review_report": report}


def test_native_review_state_and_original_editor_wrapper():
    from types import SimpleNamespace
    from soak_inbox import require_editorial_readiness
    from soak_profile_evidence import matches_document
    source = SimpleNamespace(title="Событие", url="https://example.invalid/item", text="Отчёт")
    draft = {"title":source.title, "body":"Событие\n\nОтчёт\n\nИсточник: https://example.invalid/item",
             "decision":"review","checks":["EDITOR_REVIEW_REQUIRED"]}
    pin = {"draft":draft, "draft_state":"review_pending"}
    assert matches_document(source,pin,source.text)
    with pytest.raises(ValueError,match="SOAK_EDITORIAL_REVIEW_REQUIRED"):
        require_editorial_readiness(pin)
    draft.update(decision="accept", checks=[])
    require_editorial_readiness(pin)
    draft["body"] += " Другая сумма."
    assert not matches_document(source,pin,source.text)

def test_news_and_finance_have_distinct_per_hour_claims(tmp_path):
    from types import SimpleNamespace
    from soak_native_prepare import prepare_item, utc_start

    def interrupted(*args):
        raise RuntimeError("synthetic interruption before ingest")
    hub = SimpleNamespace(ingest=interrupted)
    args = dict(item=None,source_id="feed-00",instance="synthetic",revision="sha256:"+"a"*64,
                observation_id="one",expected_evidence="e"*64,hour=0,journal=tmp_path)
    assert utc_start("2026-11-27T12:00:00Z") == utc_start("1795780800")
    for profile in ("news","finance","recipes"):
        with pytest.raises(RuntimeError,match="synthetic interruption"):
            prepare_item(hub,profile=profile,**args)
        with pytest.raises(ValueError,match="CLAIM_REQUIRES_RECONCILIATION"):
            prepare_item(hub,profile=profile,**args)
    assert sorted(p.name for p in tmp_path.glob("*.claim")) == ["synthetic-finance-00.claim","synthetic-news-00.claim","synthetic-recipes-00.claim"]
