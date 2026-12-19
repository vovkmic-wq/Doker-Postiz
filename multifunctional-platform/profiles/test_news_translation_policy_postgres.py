"""Isolated PostgreSQL RLS and real C05 verification for NEWS review evidence."""

import hashlib
import os
import secrets
import uuid

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import news_translation_policy as policy
from test_news_translation_policy import (MATERIAL, native_draft, profile_with_translation_rights,
                                          quality_factory)
from artifact_raw_adapter import C05RawAssetAdapter
from artifact_store import VolumeAssetStore
from recipe_rules_asset import C05RecipeRulesAdapter


def _admin_dsn():
    dsn = os.environ.get("NEWS_TRANSLATION_TEST_ADMIN_DSN")
    if (os.environ.get("NEWS_TRANSLATION_TEST_DISPOSABLE") != "1" or not dsn):
        pytest.skip("isolated NEWS translation PostgreSQL admin DSN not configured")
    parsed = conninfo_to_dict(dsn)
    if (parsed.get("host") not in {"127.0.0.1", "localhost", "::1"}
            or not parsed.get("dbname", "").endswith(("_fixture", "_test"))):
        pytest.fail("NEWS translation integration requires a loopback disposable database")
    return dsn, parsed


def test_postgres_role_is_instance_scoped_and_c05_quality_evidence_roundtrips(tmp_path):
    admin_dsn, admin = _admin_dsn()
    suffix = uuid.uuid4().hex[:10]
    own_instance = "e8-news-own-" + suffix
    foreign_instance = "e8-news-other-" + suffix
    own_password, foreign_password = secrets.token_urlsafe(36), secrets.token_urlsafe(36)
    journal = policy.PostgresNewsTranslationJournal(lambda: psycopg.connect(admin_dsn))
    journal.initialize()
    with psycopg.connect(admin_dsn) as connection:
        own_role = policy.provision_news_translation_role(connection, instance_id=own_instance,
                                                          password=own_password)
        foreign_role = policy.provision_news_translation_role(connection, instance_id=foreign_instance,
                                                              password=foreign_password)
    own_dsn = make_conninfo(admin_dsn, user=own_role, password=own_password)
    foreign_dsn = make_conninfo(admin_dsn, user=foreign_role, password=foreign_password)
    own_journal = policy.PostgresNewsTranslationJournal(lambda: psycopg.connect(own_dsn))
    foreign_journal = policy.PostgresNewsTranslationJournal(lambda: psycopg.connect(foreign_dsn))

    def identity(instance, value):
        return {"instance_id": instance, "profile_revision": "sha256:" + "a" * 64,
                "observation_id": "obs-" + value, "draft_id": "draft-" + value,
                "draft_revision": 1, "input_sha256": hashlib.sha256(value.encode()).hexdigest(),
                "policy_sha256": "b" * 64}

    foreign_identity = identity(foreign_instance, "foreign")
    foreign_claim = foreign_journal.claim(foreign_identity)
    foreign_evidence_ref = {"c05": {"asset": {"asset_id": "c05-foreign", "revision": 1,
                                                  "sha256": "c" * 64}},
                            "evidence_sha256": "d" * 64}
    foreign_journal.finish(foreign_claim["claim_id"], "rejected", foreign_evidence_ref)

    with psycopg.connect(own_dsn) as connection:
        assert connection.execute(
            "SELECT count(*) FROM editorial_news.translation_review_claims WHERE instance_id=%s",
            (foreign_instance,),
        ).fetchone()[0] == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(
                "INSERT INTO editorial_news.translation_review_claims "
                "(instance_id,profile_revision,observation_id,draft_id,draft_revision,input_sha256,"
                "policy_sha256,claim_id,state) VALUES (%s,%s,%s,%s,1,%s,%s,%s,'claimed')",
                (foreign_instance, "sha256:" + "a" * 64, "forged-observation", "forged-draft",
                 "e" * 64, "b" * 64, "forged-" + suffix),
            )
    with psycopg.connect(admin_dsn) as connection:
        assert connection.execute("SELECT rolsuper,rolcreatedb,rolcreaterole,rolbypassrls "
                                  "FROM pg_roles WHERE rolname=%s", (own_role,)).fetchone() == (False, False, False, False)
        assert connection.execute("SELECT has_table_privilege(%s,%s,'DELETE')",
                                  (own_role, "editorial_news.translation_review_claims")).fetchone()[0] is False
        members = connection.execute("SELECT count(*) FROM pg_auth_members m "
            "JOIN pg_roles r ON r.oid=m.member WHERE r.rolname=%s", (own_role,)).fetchone()[0]
        assert members == 0

    # Use the actual local C05 VolumeAssetStore and signed Recipe adapter, not a fake.
    store = VolumeAssetStore(tmp_path / "c05-news")
    key = Ed25519PrivateKey.generate()
    principal = {"subject": own_instance, "read_scopes": ["source", "preparation"],
                 "write_scopes": ["source", "preparation"]}
    terms = b"Owned synthetic E8 fixture terms permit full translation."
    terms_ref = policy.persist_source_terms_asset(store, principal=principal, terms=terms,
        signer=key.sign, verifier=key.public_key().verify, key_id="news-pg-test")
    original = b"<rss><item><title>synthetic original</title></item></rss>"
    original_ref = C05RawAssetAdapter(store, principal=principal).put(
        original, expected_sha256=hashlib.sha256(original).hexdigest())
    c05 = C05RecipeRulesAdapter(store, principal=principal, signer=key.sign,
                                verifier=key.public_key().verify, key_id="news-pg-test")
    source_refs = [{key: ref[key] for key in ("asset_id", "revision", "sha256")}
                   for ref in (terms_ref, original_ref)]
    for ref, expected, kind in ((source_refs[0], hashlib.sha256(terms).hexdigest(), "source_terms"),
                                (source_refs[1], hashlib.sha256(original).hexdigest(), "source_original")):
        assert policy.verify_c05_source_asset(c05, ref, expected_sha256=expected,
                                               expected_kind=kind) == ref
    profile = profile_with_translation_rights()
    profile["instance_id"] = own_instance
    profile["sources"][0]["rights"]["evidence_hashes"] = [source_refs[0]["sha256"]]
    material = dict(MATERIAL)
    draft_pin, revision_payload = native_draft()
    quality, translator, reviewer = quality_factory()
    identity_material = dict(material)
    try:
        result = policy.review_news_translation(
            profile=profile, profile_revision="sha256:" + "a" * 64, material=material,
            draft_pin=draft_pin, revision_payload=revision_payload,
            source_asset_refs=source_refs, quality=quality, journal=own_journal, c05_adapter=c05,
            read_current_draft=lambda: (draft_pin, revision_payload),
            read_current_material=lambda: identity_material, now=1000,
        )
        assert result["state"] == "passed_review_only" and result["publishable"] is False
        assert result["external_sends"] == 0 and result["native_checks_preserved"] is True
        saved = policy.read_quality_evidence(c05, result["evidence"]["c05"],
                                             expected_sha256=result["evidence"]["evidence_sha256"])
        assert saved["native_checks"] == ["TRANSLATION_EDITOR_REVIEW"]
        assert saved["draft_content_sha256"] == draft_pin["draft_content_sha256"]
        replay_quality, _, _ = quality_factory()
        replay = policy.review_news_translation(
            profile=profile, profile_revision="sha256:" + "a" * 64, material=material,
            draft_pin=draft_pin, revision_payload=revision_payload,
            source_asset_refs=source_refs, quality=replay_quality, journal=own_journal, c05_adapter=c05,
            read_current_draft=lambda: (draft_pin, revision_payload),
            read_current_material=lambda: identity_material, now=1000,
        )
        replay_quality.spelling.close()
        assert replay["replayed"] is True and replay["evidence"] == result["evidence"]
        assert translator.calls == 0 and reviewer.calls == 1
    finally:
        quality.spelling.close()
