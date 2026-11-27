"""Regressions for independent native profile evidence checks."""

import base64
import hashlib
import io

from PIL import Image
import pytest

from media_candidate_gate import verify_image_bytes
from soak_c05_reader import read_asset
from soak_finance_projection import bulletin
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
