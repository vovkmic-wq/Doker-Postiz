"""One-shot English NEWS quality review remains separate from native approval."""

import base64
import copy
import hashlib
import json
from pathlib import Path

import httpx
import pytest

import news_translation_policy as module
from max_postiz_agent.article_links import REFERENCE_CONTRACT
from max_postiz_agent.article_attribution import article_footer
from max_postiz_agent.config import fingerprint
from max_postiz_agent.translation import MADLAD_MODEL


PROFILE = json.loads((Path(__file__).parent / "examples/news.json").read_text(encoding="utf-8"))
SOURCE = {
    "source_id": "synthetic-news-source", "kind": "rss", "url": "https://fixture.example.test/news.xml",
    "enabled": False, "collector": {"max_items_per_run": 10, "language_hint": "en", "full_text": True},
    "rights": {"status": "verified", "basis": "synthetic fixture terms explicitly grant full translation",
               "evidence_hashes": ["a" * 64], "allowed_uses": ["full_translation"]},
}
MATERIAL = {
    "id": "material-news-1", "observation_id": "observation-news-1", "source_id": SOURCE["source_id"],
    "external_id": "fixture-article-1", "url": "https://fixture.example.test/news/1",
    "title": "Observatory reports a new telescope campaign",
    "text": "The observatory announced that its new telescope will observe distant galaxies during the next campaign.",
    "language": "en", "published_at": 950, "updated_at": None,
}
TRANSLATION = "Обсерватория сообщила, что её новый телескоп будет наблюдать далёкие галактики во время следующей программы."


def profile_with_translation_rights():
    profile = copy.deepcopy(PROFILE)
    profile["instance_id"] = "news-synthetic-review"
    profile["topics"] = {"include": ["observatory"], "exclude": [], "languages": ["en"]}
    profile["sources"] = [copy.deepcopy(SOURCE)]
    profile["pipeline"] = {"translation": "required", "independent_review": "required"}
    profile["profile_options"]["translation_policy"] = {
        "contract": module.POLICY_CONTRACT, "mode": "review_only", "requested_use": "full_translation",
        "review_rubric": "hourly-practical-v1", "reference_contract": REFERENCE_CONTRACT,
        "translation_model": MADLAD_MODEL, "reviewer_model": "proxmox/qwen25-coder-7b",
    }
    return profile


def native_draft():
    payload = {"title": "Телескоп наблюдает галактики",
               "body": "Телескоп наблюдает галактики\n\n" + TRANSLATION + "\n\n"
                       + article_footer(MATERIAL["url"]),
               "decision": "review", "checks": ["TRANSLATION_EDITOR_REVIEW"],
               "source_ids": [MATERIAL["id"]]}
    return ({"draft_id": "draft-news-1", "draft_revision": 3,
             "draft_content_sha256": fingerprint(payload), "story_id": "story-news-1",
             "draft_state": "review_pending", "draft": payload}, payload)


class MemoryJournal:
    def __init__(self):
        self.rows = {}

    def claim(self, identity):
        key = tuple(identity[name] for name in ("instance_id", "profile_revision", "observation_id",
                                                "draft_id", "draft_revision"))
        old = self.rows.get(key)
        if old:
            if old["input_sha256"] != identity["input_sha256"] or old["policy_sha256"] != identity["policy_sha256"]:
                raise module.NewsTranslationPolicyError("NEWS_TRANSLATION_IDENTITY_CONFLICT")
            if old["state"] in {"passed_review_only", "rejected"}:
                return {"state": old["state"], "claim_id": old["claim_id"], "evidence": old["evidence"], "new": False}
            raise module.NewsTranslationPolicyError("NEWS_TRANSLATION_RECONCILIATION_REQUIRED")
        claim_id = "claim-" + hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:24]
        self.rows[key] = {**identity, "claim_id": claim_id, "state": "claimed", "evidence": None}
        return {"state": "claimed", "claim_id": claim_id, "new": True}

    def finish(self, claim_id, state, evidence):
        row = next((item for item in self.rows.values() if item["claim_id"] == claim_id), None)
        if not row or row["state"] != "claimed" or state not in module.TERMINAL_STATES:
            raise module.NewsTranslationPolicyError("NEWS_TRANSLATION_CLAIM_STATE_UNKNOWN")
        row.update(state=state, evidence=copy.deepcopy(evidence))
        return {"state": state, "evidence": copy.deepcopy(evidence)}

    def read(self, identity):
        key = tuple(identity[name] for name in ("instance_id", "profile_revision", "observation_id",
                                                "draft_id", "draft_revision"))
        row = self.rows.get(key)
        if not row:
            return None
        return {"claim_id": row["claim_id"], "state": row["state"], "evidence": copy.deepcopy(row["evidence"])}


class MemoryC05Store:
    def __init__(self):
        self.raw = {}
        self.writes = 0
        self.corrupt = False

    def head(self, principal, request):
        ref = request["asset"]
        raw, metadata = self.raw[ref["asset_id"]]
        return {"asset": ref, "byte_length": len(raw), "integrity": "verified", "metadata": metadata}

    def read_chunk(self, principal, request):
        ref = request["asset"]
        raw, _ = self.raw[ref["asset_id"]]
        piece = raw[request["offset"]:request["offset"] + request["max_bytes"]]
        if self.corrupt and request["offset"] == 0:
            piece = b"X" + piece[1:]
        return {"asset": ref, "offset": request["offset"], "total_bytes": len(raw),
                "byte_length": len(piece), "sha256": hashlib.sha256(piece).hexdigest(),
                "data_base64": base64.b64encode(piece).decode(), "eof": request["offset"] + len(piece) >= len(raw)}


class MemoryC05Adapter:
    def __init__(self):
        self.store = MemoryC05Store()
        self.principal = {"subject": "synthetic-news-review", "read_scopes": ["preparation"],
                          "write_scopes": ["preparation"]}

    def _persist_asset(self, *, raw, operation_id, trace_id, kind, media_type, rights_evidence, pin_reference_id):
        self.store.writes += 1
        digest = hashlib.sha256(raw).hexdigest()
        asset = {"asset_id": "asset-news-review", "revision": 1, "sha256": digest}
        self.store.raw[asset["asset_id"]] = (raw, {"kind": kind, "scope": "preparation",
                                                  "rights_evidence": rights_evidence})
        return asset, {"pin": {"asset": asset, "reference_id": pin_reference_id}, "signature": "synthetic"}


class FakeTranslator:
    model = MADLAD_MODEL
    immutable_candidates = True

    def __init__(self, failure=None):
        self.calls = 0
        self.failure = failure

    def generate_text(self, prompt):
        self.calls += 1
        if self.failure:
            raise self.failure
        return json.dumps({"title": "Телескоп наблюдает галактики", "body": TRANSLATION}, ensure_ascii=False), {}


class FakeReviewer:
    model = "proxmox/qwen25-coder-7b"
    last_completed_generation = None

    def __init__(self, approved=True, failure=None):
        self.calls = 0
        self.approved = approved
        self.failure = failure

    def generate_text(self, prompt):
        self.calls += 1
        if self.failure:
            raise self.failure
        return json.dumps({"approved": self.approved, "topic": "science",
                           "issues": [] if self.approved else ["The translation changes the central claim."],
                           "warnings": []}) ,


def quality_factory(*, approved=True, failure=None):
    from max_postiz_agent.article_quality import HOURLY_PRACTICAL_REVIEW_RUBRIC
    from max_postiz_agent.article_quality import ArticleQuality

    translator, reviewer = FakeTranslator(), FakeReviewer(approved, failure)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"matches": []}))
    prompt_dir = Path(__file__).parents[2] / "data/platform-e0/build-source-20261125/prompts"
    quality = ArticleQuality(translator, reviewer, prompt_dir=prompt_dir, trace=None,
                             review_rubric=HOURLY_PRACTICAL_REVIEW_RUBRIC,
                             reference_contract=REFERENCE_CONTRACT, transport=transport)
    return quality, translator, reviewer


def run_review(*, approved=True, failure=None, rights=None, readback=None, source_readback=None,
               draft_text_mutator=None):
    profile = profile_with_translation_rights()
    if rights is not None:
        profile["sources"][0]["rights"] = rights
    draft_pin, revision_payload = native_draft()
    if draft_text_mutator:
        revision_payload = draft_text_mutator(copy.deepcopy(revision_payload))
        draft_pin = copy.deepcopy(draft_pin)
        draft_pin["draft"] = revision_payload
        draft_pin["draft_content_sha256"] = fingerprint(revision_payload)
    material = copy.deepcopy(MATERIAL)
    journal, c05 = MemoryJournal(), MemoryC05Adapter()
    quality, translator, reviewer = quality_factory(approved=approved, failure=failure)
    active_pin, active_payload = draft_pin, revision_payload
    def read_current():
        if readback:
            return readback(active_pin, active_payload)
        return copy.deepcopy(active_pin), copy.deepcopy(active_payload)
    try:
        result = module.review_news_translation(
            profile=profile, profile_revision=7, material=material, draft_pin=draft_pin,
            revision_payload=revision_payload, source_asset_refs=[{"asset_id": "raw-news-1", "revision": 1,
                                                                    "sha256": "a" * 64}],
            quality=quality, journal=journal, c05_adapter=c05, read_current_draft=read_current,
            read_current_material=source_readback if callable(source_readback) else lambda: copy.deepcopy(source_readback or material),
            now=1000,
        )
    finally:
        quality.spelling.close()
    return result, profile, material, draft_pin, revision_payload, journal, c05, translator, reviewer


def test_full_translation_rights_are_required_before_claim_or_models():
    with pytest.raises(module.NewsTranslationPolicyError, match="RIGHTS_NOT_GRANTED"):
        run_review(rights={"status": "verified", "basis": "summary only", "evidence_hashes": ["a" * 64],
                           "allowed_uses": ["summary"]})


def test_pass_is_review_only_bound_to_immutable_native_revision_and_c05_readback():
    result, _, _, draft_pin, payload, journal, c05, translator, reviewer = run_review()
    assert result["state"] == "passed_review_only"
    assert result["publishable"] is False and result["external_sends"] == 0 and result["replayed"] is False
    assert result["native_checks_preserved"] is True
    assert payload["checks"] == ["TRANSLATION_EDITOR_REVIEW"]
    row = next(iter(journal.rows.values()))
    assert journal.read(row)["state"] == "passed_review_only"
    assert c05.store.writes == 1 and translator.calls == 0 and reviewer.calls == 1
    evidence = module.read_quality_evidence(c05, result["evidence"]["c05"],
                                           expected_sha256=result["evidence"]["evidence_sha256"])
    assert evidence["draft_content_sha256"] == draft_pin["draft_content_sha256"]
    assert evidence["native_checks"] == payload["checks"]
    assert evidence["publishable"] is False and evidence["approval_created"] is False


def test_exact_replay_reads_same_c05_evidence_without_model_or_asset_write():
    result, profile, material, draft_pin, revision_payload, journal, c05, translator, reviewer = run_review()
    quality, _, _ = quality_factory()
    try:
        replay = module.review_news_translation(
            profile=profile, profile_revision=7, material=material, draft_pin=draft_pin,
            revision_payload=revision_payload, source_asset_refs=[{"asset_id": "raw-news-1", "revision": 1,
                                                                    "sha256": "a" * 64}],
            quality=quality, journal=journal, c05_adapter=c05,
            read_current_draft=lambda: (copy.deepcopy(draft_pin), copy.deepcopy(revision_payload)),
            read_current_material=lambda: copy.deepcopy(material), now=1000,
        )
    finally:
        quality.spelling.close()
    assert replay["replayed"] is True and replay["evidence"] == result["evidence"]
    assert c05.store.writes == 1 and translator.calls == 0 and reviewer.calls == 1


def test_substantive_rejection_is_saved_and_never_resampled_for_exact_identity():
    result, profile, material, draft_pin, revision_payload, journal, c05, translator, reviewer = run_review(approved=False)
    assert result["state"] == "rejected" and result["publishable"] is False
    evidence = module.read_quality_evidence(c05, result["evidence"]["c05"],
                                           expected_sha256=result["evidence"]["evidence_sha256"])
    assert evidence["result"] == {"code": "ARTICLE_QUALITY_REJECTED"}
    assert evidence["trace"][-1]["phase"] == "rejected"
    quality, _, _ = quality_factory()
    try:
        replay = module.review_news_translation(
            profile=profile, profile_revision=7, material=material, draft_pin=draft_pin,
            revision_payload=revision_payload, source_asset_refs=[{"asset_id": "raw-news-1", "revision": 1,
                                                                    "sha256": "a" * 64}],
            quality=quality, journal=journal, c05_adapter=c05,
            read_current_draft=lambda: (copy.deepcopy(draft_pin), copy.deepcopy(revision_payload)),
            read_current_material=lambda: copy.deepcopy(material), now=1000,
        )
    finally:
        quality.spelling.close()
    assert replay["state"] == "rejected" and replay["replayed"] is True and c05.store.writes == 1
    assert translator.calls == 0 and reviewer.calls == 1


def test_unknown_model_outcome_is_durable_and_blocks_reexecution():
    from max_postiz_agent.config import AgentError

    result, profile, material, draft_pin, revision_payload, journal, c05, translator, reviewer = run_review(
        failure=AgentError("TRANSLATION_SERVICE_UNAVAILABLE", 503))
    assert result["state"] == "unknown" and result["publishable"] is False
    quality, _, _ = quality_factory()
    try:
        with pytest.raises(module.NewsTranslationPolicyError, match="RECONCILIATION_REQUIRED"):
            module.review_news_translation(
                profile=profile, profile_revision=7, material=material, draft_pin=draft_pin,
                revision_payload=revision_payload, source_asset_refs=[{"asset_id": "raw-news-1", "revision": 1,
                                                                        "sha256": "a" * 64}],
                quality=quality, journal=journal, c05_adapter=c05,
                read_current_draft=lambda: (copy.deepcopy(draft_pin), copy.deepcopy(revision_payload)),
                read_current_material=lambda: copy.deepcopy(material), now=1000,
            )
    finally:
        quality.spelling.close()
    assert translator.calls == 0 and reviewer.calls == 1 and c05.store.writes == 1


def test_native_revision_mutation_during_quality_fails_closed_without_approval():
    changed = {"title": "Changed", "body": "Changed", "decision": "review",
               "checks": ["TRANSLATION_EDITOR_REVIEW"], "source_ids": [MATERIAL["id"]]}
    def readback(pin, _payload):
        current = copy.deepcopy(pin)
        current["draft_revision"] += 1
        current["draft"] = changed
        current["draft_content_sha256"] = fingerprint(changed)
        return current, changed
    result, _, _, _, _, _, c05, _, _ = run_review(readback=readback)
    assert result["state"] == "unknown" and result["publishable"] is False
    assert c05.store.writes == 1


def test_review_rejects_candidate_when_quality_normalization_changes_native_draft():
    result, _, _, _, _, _, c05, _, reviewer = run_review(
        draft_text_mutator=lambda payload: {**payload, "title": "  " + payload["title"] + "  "})
    assert result["state"] == "unknown" and result["publishable"] is False
    evidence = module.read_quality_evidence(c05, result["evidence"]["c05"],
                                            expected_sha256=result["evidence"]["evidence_sha256"])
    assert evidence["result"] == {"code": "NEWS_TRANSLATION_DRAFT_CANDIDATE_MISMATCH"}
    assert reviewer.calls == 0


def test_c05_corruption_is_detected_on_replay_without_model_retry():
    result, profile, material, draft_pin, revision_payload, journal, c05, translator, reviewer = run_review()
    c05.store.corrupt = True
    quality, _, _ = quality_factory()
    try:
        with pytest.raises(module.NewsTranslationPolicyError, match="C05_READBACK_INVALID|C05_READBACK_MISMATCH"):
            module.review_news_translation(
                profile=profile, profile_revision=7, material=material, draft_pin=draft_pin,
                revision_payload=revision_payload, source_asset_refs=[{"asset_id": "raw-news-1", "revision": 1,
                                                                        "sha256": "a" * 64}],
                quality=quality, journal=journal, c05_adapter=c05,
                read_current_draft=lambda: (copy.deepcopy(draft_pin), copy.deepcopy(revision_payload)),
                read_current_material=lambda: copy.deepcopy(material), now=1000,
            )
    finally:
        quality.spelling.close()
    assert translator.calls == 0 and reviewer.calls == 1 and c05.store.writes == 1



def test_source_invalidated_after_model_response_remains_unknown():
    snapshots = iter([copy.deepcopy(MATERIAL), {}])
    result, _, _, _, _, _, c05, _, reviewer = run_review(source_readback=lambda: next(snapshots))
    assert result["state"] == "unknown" and result["publishable"] is False and reviewer.calls == 1
    evidence = module.read_quality_evidence(c05, result["evidence"]["c05"],
                                            expected_sha256=result["evidence"]["evidence_sha256"])
    assert evidence["result"]["code"] == "NEWS_TRANSLATION_SOURCE_CHANGED_DURING_REVIEW"
