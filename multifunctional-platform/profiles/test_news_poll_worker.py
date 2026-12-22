"""One-shot NEWS worker integration with the exact 0.15.28 collector and fakes."""

from __future__ import annotations

import importlib
import importlib.util
import hashlib
import json
from contextlib import contextmanager
from contextlib import nullcontext
import sys
import tomllib
import uuid
from pathlib import Path

import httpx
import pytest

from artifact_raw_adapter import C05RawAssetAdapter
from artifact_store import VolumeAssetStore
from news_poll_worker import poll_activated_source as _poll_activated_source
from news_store import NewsStoreError
from profile_activation import compile_source_activation
from registry import canonical_config


ROOT = Path(__file__).parents[2]
PINNED_SOURCE = ROOT / "data" / "platform-e0" / "build-source-20261125"
PACKAGE_DIR = PINNED_SOURCE / "src" / "max_postiz_agent"
if not (PINNED_SOURCE / "pyproject.toml").is_file() or not PACKAGE_DIR.is_dir():
    pytest.skip("exact 0.15.28 source snapshot is not present", allow_module_level=True)
package_name = "_pinned_max_postiz_agent_01528_worker"
spec = importlib.util.spec_from_file_location(
    package_name, PACKAGE_DIR / "__init__.py", submodule_search_locations=[str(PACKAGE_DIR)]
)
package = importlib.util.module_from_spec(spec)
sys.modules[package_name] = package
spec.loader.exec_module(package)
collectors = importlib.import_module(f"{package_name}.collectors")
network = importlib.import_module(f"{package_name}.network")
assert package.__version__ == "0.15.28"
assert tomllib.loads((PINNED_SOURCE / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"] == "0.15.28"


def poll_activated_source(**kwargs):
    """Supply synthetic issuer and durable-lease boundaries for one-shot tests."""
    from unittest.mock import patch

    def lease(**request):
        return {
            "status": "leased",
            "admission_receipt": {
                "allowed": True, "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED",
                "policy_id": "synthetic-policy", "policy_revision": 1,
                "policy_sha256": "a" * 64, "snapshot_sha256": "b" * 64,
                "operation": "new_collection", "profile": "news",
                "instance_id": request["instance_id"],
            },
        }

    kwargs.setdefault("poll_lease_begin", lease)
    kwargs.setdefault("poll_admission_request", lambda **request: {
        "status": "issued", "assertion_id": request["request_id"],
        "request_id": request["request_id"], "admission_state": "allowed",
        "reason_code": "STORAGE_ADMISSION_ALLOWED",
    })
    with patch("news_poll_worker.snapshot_admission_lock", nullcontext):
        return _poll_activated_source(**kwargs)


NOW = 1795694400.0
FEED_URL = "https://feed.example.test/rss"
FEED = b"""<?xml version='1.0'?><rss version='2.0'><channel><title>Feed</title>
<item><guid>news-1</guid><title>Synthetic news</title><link>https://news.example.test/1</link>
<description>Fresh synthetic article body</description><pubDate>Thu, 26 Nov 2026 11:00:00 GMT</pubDate>
<updated>Thu, 26 Nov 2026 11:30:00 GMT</updated></item></channel></rss>"""


class SourceFixture:
    def __init__(self, response):
        self.response = response
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        return httpx.Response(self.response[0], content=self.response[1],
                              headers=self.response[2], request=request)


class LockConnection:
    def __init__(self, lock=True):
        self.lock = lock
        self.calls = []

    def cursor(self):
        return LockCursor(self)


class LockCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, statement, params=None):
        self.connection.calls.append(statement)
        self.result = (self.connection.lock,)

    def fetchone(self):
        return self.result


def profile_record(source=None):
    profile = json.loads((ROOT / "multifunctional-platform/profiles/examples/news.json").read_text(
        encoding="utf-8"))
    profile["sources"] = [source or {
        "source_id": "feed-one", "kind": "rss", "url": FEED_URL, "enabled": False,
        "article_url_policy": {"origin": "https://news.example.test", "path_prefixes": ["/1"]},
        "collector": {"max_items_per_run": 10, "language_hint": "en", "full_text": False},
        "rights": {"status": "verified", "basis": "synthetic test grant",
                   "evidence_hashes": ["a" * 64], "allowed_uses": ["summary"]},
    }]
    _, revision = canonical_config(profile)
    return {"config": profile, "revision": revision}


def activation_for(record):
    command_id = str(uuid.uuid4())
    plan = compile_source_activation(
        record["config"], profile_revision=record["revision"],
        expected_profile_revision=record["revision"], command_id=command_id,
        actor="synthetic-owner", state="polling", source_ids=["feed-one"],
    )
    return {"activation_revision": 1, "profile_revision": record["revision"],
            "state": "polling", "source_ids": ["feed-one"],
            "plan_sha256": plan["plan_sha256"], "command_id": command_id,
            "actor": "synthetic-owner"}


def make_http(status=200, body=FEED, headers=None):
    fixture = SourceFixture((status, body, headers or {"etag": '"feed-v1"'}))
    http = network.SafeHTTP(
        transport=httpx.MockTransport(fixture),
        resolver=lambda host, port, **kwargs: [
            (None, None, None, None, ("93.184.216.34", port))
        ],
    )
    return fixture, http


def snapshot():
    return {"instance_id": "news-template", "source_id": "feed-one", "cursor": None,
            "cursor_revision": 0,
            "poll_state": {"consecutive_failures": 0, "last_attempt_at": None,
                           "last_success_at": None, "next_poll_at": 0,
                           "last_error_code": None, "last_outcome": "success"},
            "poll_revision": 0}


def test_one_shot_worker_uses_pinned_collector_and_commits_c05_receipt(monkeypatch, tmp_path):
    import news_poll_worker as worker

    record = profile_record()
    activation = activation_for(record)
    fixture, http = make_http()
    raw = C05RawAssetAdapter(
        VolumeAssetStore(tmp_path / "c05"),
        principal={"subject": "news-worker", "write_scopes": ["source"],
                   "read_scopes": ["source"]},
    )
    seen = {}
    compiled_source = {}
    fence_held = False
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: snapshot())

    @contextmanager
    def fence():
        nonlocal fence_held
        fence_held = True
        try:
            yield activation
        finally:
            fence_held = False

    def commit(connection, **kwargs):
        assert fence_held is True
        seen.update(kwargs)
        return {"page": {"cursor_revision": 1}, "candidates": [{"persisted": True}],
                "poll": {"revision": 1}}

    def collect(source, cursor, client, root):
        compiled_source.update(source)
        return collectors.collect_web(source, cursor, client, root)

    monkeypatch.setattr(worker, "commit_legacy_poll_batch", commit)
    connection = LockConnection()
    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        activation_fence=fence, connection=connection, http=http,
        raw_store=raw, root=ROOT, collector=collect, now=lambda: NOW,
    )
    http.close()

    assert result["status"] == "success" and result["items_seen"] == 1
    assert result["cursor_revision"] == 1 and result["poll_revision"] == 1
    assert result["poll_lag_seconds"] == 0
    assert fixture.requests and all(request.method == "GET" for request in fixture.requests)
    assert seen["source_observation"]["parser_version"] == "max-postiz-agent-0.15.28.collect_web-v1"
    assert seen["activation_revision"] == activation["activation_revision"]
    assert seen["profile_revision"] == activation["profile_revision"] == record["revision"]
    assert seen["items"][0].updated_at == 1795692600
    assert len(seen["raw_pages"]) == 1
    assert seen["raw_receipt"]["sha256"] == seen["source_observation"]["raw_hash"].removeprefix("sha256:")
    assert seen["items"][0].external_id == "news-1"
    assert compiled_source["article_url_policy"] == {
        "origin": "https://news.example.test", "path_prefixes": ["/1"]
    }
    assert connection.calls.count("SELECT pg_advisory_unlock(hashtextextended(%s, 0))") == 1


@pytest.mark.parametrize(("terms", "expected_status", "expected_error", "redirect_license"), [
    (b"Synthetic license terms v1", "success", None, False),
    (b"Synthetic license terms v2", "failed", "SOURCE_LICENSE_TERMS_CHANGED", False),
    (b"Synthetic license terms v1", "failed", "SOURCE_LICENSE_URL_CHANGED", True),
])
def test_worker_revalidates_pinned_license_terms_before_collection(
        monkeypatch, tmp_path, terms, expected_status, expected_error, redirect_license):
    import news_poll_worker as worker

    license_url = "https://license.example.test/terms"
    terms_v1 = b"Synthetic license terms v1"
    record = profile_record()
    rights = record["config"]["sources"][0]["rights"]
    rights.update({"license_url": license_url,
                   "license_terms_sha256": hashlib.sha256(terms_v1).hexdigest()})
    rights["evidence_hashes"].append(rights["license_terms_sha256"])
    _, record["revision"] = canonical_config(record["config"])
    activation = activation_for(record)
    requests = []

    def respond(request):
        requests.append(str(request.url))
        if request.url.path == "/terms":
            if redirect_license and request.headers.get("host") == "license.example.test":
                return httpx.Response(302, headers={
                    "location": "https://mirror.example.test/terms"
                }, request=request)
            return httpx.Response(200, content=terms, request=request)
        return httpx.Response(200, content=FEED, headers={"etag": '"feed-v1"'}, request=request)

    http = network.SafeHTTP(
        transport=httpx.MockTransport(respond),
        resolver=lambda host, port, **kwargs: [
            (None, None, None, None, ("93.184.216.34", port))
        ],
    )
    raw = C05RawAssetAdapter(
        VolumeAssetStore(tmp_path / "c05-license"),
        principal={"subject": "news-worker", "write_scopes": ["source"],
                   "read_scopes": ["source"]},
    )
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: snapshot())
    seen = {}

    def commit(connection, **kwargs):
        seen.update(kwargs)
        if "state" in kwargs:
            return {"revision": 1}
        return {"page": {"cursor_revision": 1}, "candidates": [], "poll": {"revision": 1}}

    monkeypatch.setattr(worker, "commit_legacy_poll_batch", commit)
    monkeypatch.setattr(worker, "commit_source_poll_outcome", commit)
    parsed = []

    def collector(*args):
        parsed.append(True)
        return collectors.collect_web(*args)

    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        activation_fence=lambda: nullcontext(activation), connection=LockConnection(), http=http,
        raw_store=raw, root=ROOT, collector=collector, now=lambda: NOW,
    )
    http.close()

    assert result["status"] == expected_status
    assert result.get("error_code") == expected_error
    assert requests[0].endswith("/terms")
    assert any(request.endswith("/rss") for request in requests) is (expected_status == "success")
    assert bool(parsed) is (expected_status == "success")
    assert seen["raw_pages"]
    assert any(page["receipt"]["sha256"] == hashlib.sha256(terms).hexdigest()
               for page in seen["raw_pages"])
    if expected_status == "failed":
        assert result["cursor_revision"] == 0
        assert seen["state"]["last_outcome"] == "failure"


def test_worker_records_bad_item_with_receipted_raw_without_advancing_cursor(monkeypatch, tmp_path):
    import news_poll_worker as worker

    record = profile_record()
    activation = activation_for(record)
    bad_feed = (FEED.replace(b"<pubDate>Thu, 26 Nov 2026 11:00:00 GMT</pubDate>", b"")
                .replace(b"<updated>Thu, 26 Nov 2026 11:30:00 GMT</updated>", b""))
    _, http = make_http(body=bad_feed)
    raw = C05RawAssetAdapter(
        VolumeAssetStore(tmp_path / "c05"),
        principal={"subject": "news-worker", "write_scopes": ["source"],
                   "read_scopes": ["source"]},
    )
    seen = {}
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: snapshot())

    def commit(connection, **kwargs):
        seen.update(kwargs)
        return {"revision": 1}

    monkeypatch.setattr(worker, "commit_source_poll_outcome", commit)
    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        activation_fence=lambda: nullcontext(activation), connection=LockConnection(), http=http,
        raw_store=raw, root=ROOT, collector=collectors.collect_web, now=lambda: NOW,
    )
    http.close()

    assert result["status"] == "failed"
    assert result["error_code"] == "LEGACY_ITEM_PUBLISHED_AT_INVALID"
    assert result["source_id"] == "feed-one"
    assert "failure_type" not in result
    assert result["cursor_revision"] == 0
    assert result["poll_lag_seconds"] == 0
    assert len(seen["raw_pages"]) == 1
    assert seen["raw_pages"][0]["observation"]["completeness"] == "unknown"
    assert (seen["raw_pages"][0]["receipt"]["sha256"]
            == seen["raw_pages"][0]["observation"]["raw_hash"].removeprefix("sha256:"))
    assert seen["state"]["last_outcome"] == "failure"
    assert seen["activation_revision"] == activation["activation_revision"]
    assert seen["profile_revision"] == activation["profile_revision"] == record["revision"]


def test_worker_reports_sanitized_type_for_unclassified_collector_failure(monkeypatch, tmp_path):
    import news_poll_worker as worker

    record = profile_record()
    activation = activation_for(record)
    _, http = make_http()
    raw = C05RawAssetAdapter(
        VolumeAssetStore(tmp_path / "c05"),
        principal={"subject": "news-worker", "write_scopes": ["source"],
                   "read_scopes": ["source"]},
    )
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: snapshot())
    monkeypatch.setattr(worker, "commit_source_poll_outcome", lambda *args, **kwargs: {"revision": 1})

    def broken_collector(*_args):
        raise RuntimeError("private upstream diagnostic")

    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        activation_fence=lambda: nullcontext(activation), connection=LockConnection(), http=http,
        raw_store=raw, root=ROOT, collector=broken_collector, now=lambda: NOW,
    )
    http.close()

    assert result["status"] == "failed"
    assert result["source_id"] == "feed-one"
    assert result["error_code"] == "COLLECTOR_FAILED"
    assert result["failure_type"] == "RuntimeError"
    assert "private upstream diagnostic" not in repr(result)


def test_worker_commits_every_page_receipt_for_pinned_json_pagination(monkeypatch, tmp_path):
    import news_poll_worker as worker

    source = {
        "source_id": "feed-one", "kind": "api", "url": "https://api.example.test/items",
        "enabled": False,
        "article_url_policy": {"origin": "https://news.example.test", "path_prefixes": ["/1", "/2"]},
        "collector": {
            "max_items_per_run": 10, "language_hint": "en", "full_text": False,
            "api": {"items_path": "items", "next_path": "next", "cursor_param": "cursor",
                    "max_pages": 2,
                    "fields": {"id": "id", "text": "text", "url": "url",
                               "title": "title", "published_at": "published_at"}},
        },
        "rights": {"status": "verified", "basis": "synthetic test grant",
                   "evidence_hashes": ["a" * 64], "allowed_uses": ["summary"]},
    }
    record = profile_record(source)
    activation = activation_for(record)

    class Pages:
        def __init__(self):
            self.requests = []

        def __call__(self, request):
            self.requests.append(str(request.url))
            if request.url.params.get("cursor") == "page-2":
                body = json.dumps({"items": [{
                    "id": "story-2", "title": "Second story", "text": "Body two.",
                    "url": "https://news.example.test/2",
                    "published_at": "2026-11-26T10:30:00Z",
                }], "next": None}).encode()
            else:
                body = json.dumps({"items": [{
                    "id": "story-1", "title": "First story", "text": "Body one.",
                    "url": "https://news.example.test/1",
                    "published_at": "2026-11-26T10:00:00Z",
                }], "next": "page-2"}).encode()
            return httpx.Response(200, content=body, headers={}, request=request)

    fixture = Pages()
    http = network.SafeHTTP(
        transport=httpx.MockTransport(fixture),
        resolver=lambda host, port, **kwargs: [
            (None, None, None, None, ("93.184.216.34", port))
        ],
    )
    raw = C05RawAssetAdapter(
        VolumeAssetStore(tmp_path / "c05-pages"),
        principal={"subject": "news-worker", "write_scopes": ["source"],
                   "read_scopes": ["source"]},
    )
    seen = {}
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: snapshot())

    def commit(connection, **kwargs):
        seen.update(kwargs)
        return {"page": {"cursor_revision": 1},
                "candidates": [{"persisted": True}, {"persisted": True}],
                "poll": {"revision": 1}}

    monkeypatch.setattr(worker, "commit_legacy_poll_batch", commit)
    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        activation_fence=lambda: nullcontext(activation), connection=LockConnection(), http=http,
        raw_store=raw, root=ROOT, collector=collectors.collect_web, now=lambda: NOW,
    )
    http.close()
    assert result["status"] == "success" and result["items_seen"] == 2
    assert len(fixture.requests) == 2
    assert len(seen["raw_pages"]) == 2
    assert len({page["receipt"]["sha256"] for page in seen["raw_pages"]}) == 2
    assert seen["source_observation"] == seen["raw_pages"][-1]["observation"]
    assert seen["activation_revision"] == activation["activation_revision"]
    assert seen["profile_revision"] == activation["profile_revision"] == record["revision"]


@pytest.mark.parametrize(("second_status", "second_body", "expected_error", "expected_pages"), [
    (200, b"{invalid-json", "SOURCE_JSON_INVALID", 2),
    (429, b"", "SOURCE_HTTP_429", 1),
])
def test_worker_retains_captured_pages_after_later_page_failure_without_cursor_advance(
        monkeypatch, tmp_path, second_status, second_body, expected_error, expected_pages):
    import news_poll_worker as worker

    source = {
        "source_id": "feed-one", "kind": "api", "url": "https://api.example.test/items",
        "enabled": False,
        "article_url_policy": {"origin": "https://news.example.test", "path_prefixes": ["/1", "/2"]},
        "collector": {
            "max_items_per_run": 10, "language_hint": "en", "full_text": False,
            "api": {"items_path": "items", "next_path": "next", "cursor_param": "cursor",
                    "max_pages": 2,
                    "fields": {"id": "id", "text": "text", "url": "url",
                               "title": "title", "published_at": "published_at"}},
        },
        "rights": {"status": "verified", "basis": "synthetic test grant",
                   "evidence_hashes": ["a" * 64], "allowed_uses": ["summary"]},
    }
    record = profile_record(source)
    activation = activation_for(record)

    class Pages:
        def __init__(self):
            self.requests = []

        def __call__(self, request):
            self.requests.append(str(request.url))
            if request.url.params.get("cursor") == "page-2":
                body = second_body
                status = second_status
                headers = {"retry-after": "120"} if second_status == 429 else {}
            else:
                body = json.dumps({"items": [{
                    "id": "story-1", "title": "First story", "text": "Body one.",
                    "url": "https://news.example.test/1",
                    "published_at": "2026-11-26T10:00:00Z",
                }], "next": "page-2"}).encode()
                status, headers = 200, {}
            return httpx.Response(status, content=body, headers=headers, request=request)

    fixture = Pages()
    http = network.SafeHTTP(
        transport=httpx.MockTransport(fixture),
        resolver=lambda host, port, **kwargs: [
            (None, None, None, None, ("93.184.216.34", port))
        ],
    )
    raw = C05RawAssetAdapter(
        VolumeAssetStore(tmp_path / "c05-pages-failure"),
        principal={"subject": "news-worker", "write_scopes": ["source"],
                   "read_scopes": ["source"]},
    )
    seen = {}
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: snapshot())

    def commit(connection, **kwargs):
        seen.update(kwargs)
        return {"revision": 1}

    monkeypatch.setattr(worker, "commit_source_poll_outcome", commit)
    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        activation_fence=lambda: nullcontext(activation), connection=LockConnection(), http=http,
        raw_store=raw, root=ROOT, collector=collectors.collect_web, now=lambda: NOW,
    )
    http.close()
    assert result["status"] == "failed" and result["error_code"] == expected_error
    assert len(fixture.requests) == 2
    assert len(seen["raw_pages"]) == expected_pages
    assert all(page["observation"]["completeness"] == "unknown"
               for page in seen["raw_pages"])
    assert result["cursor_revision"] == 0


def test_worker_requires_current_activation_and_source_lock_before_fetch(monkeypatch):
    record = profile_record()
    activation = activation_for(record)
    fixture, http = make_http()
    with pytest.raises(NewsStoreError, match="POLL_ACTIVATION_INACTIVE"):
        poll_activated_source(
            profile_record=record, activation={**activation, "state": "paused"},
            source_id="feed-one", activation_reader=lambda: activation,
        activation_fence=lambda: nullcontext(activation),
            connection=LockConnection(), http=http, raw_store=object(), root=ROOT,
            collector=collectors.collect_web, now=lambda: NOW,
        )
    busy = LockConnection(lock=False)
    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        activation_fence=lambda: nullcontext(activation), connection=busy, http=http,
        raw_store=object(), root=ROOT, collector=collectors.collect_web, now=lambda: NOW,
    )
    http.close()
    assert result == {"status": "busy", "source_id": "feed-one"}
    assert fixture.requests == []


def test_worker_not_due_never_fetches_or_writes(monkeypatch):
    import news_poll_worker as worker

    record = profile_record()
    activation = activation_for(record)
    current = snapshot()
    current["poll_state"]["next_poll_at"] = NOW + 120
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: current)
    fixture, http = make_http()
    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        activation_fence=lambda: nullcontext(activation), connection=LockConnection(), http=http,
        raw_store=object(), root=ROOT, collector=collectors.collect_web, now=lambda: NOW,
    )
    http.close()
    assert result["status"] == "not_due" and result["delay_seconds"] == 120
    assert result["poll_lag_seconds"] == 0
    assert fixture.requests == []


def test_worker_429_uses_retry_after_and_preserves_cursor(monkeypatch):
    import news_poll_worker as worker

    record = profile_record()
    record["config"]["sources"][0]["collector"]["polling"] = {
        "min_interval_seconds": 60, "backoff_base_seconds": 30,
        "backoff_max_seconds": 600,
    }
    _, record["revision"] = canonical_config(record["config"])
    activation = activation_for(record)
    fixture, http = make_http(status=429, body=b"", headers={"retry-after": "120"})
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: snapshot())
    seen = {}

    def commit(connection, **kwargs):
        seen.update(kwargs)
        return {"revision": 1}

    monkeypatch.setattr(worker, "commit_source_poll_outcome", commit)
    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        activation_fence=lambda: nullcontext(activation), connection=LockConnection(), http=http,
        raw_store=object(), root=ROOT, collector=collectors.collect_web, now=lambda: NOW,
    )
    http.close()
    assert result["status"] == "failed" and result["error_code"] == "SOURCE_HTTP_429"
    assert result["next_poll_at"] == NOW + 120
    assert result["cursor_revision"] == 0
    assert seen["raw_pages"] == []
    assert seen["activation_revision"] == activation["activation_revision"]
    assert seen["profile_revision"] == activation["profile_revision"] == record["revision"]
    assert fixture.requests and fixture.requests[0].method == "GET"


def test_worker_blocks_redirect_to_private_address_before_second_request(monkeypatch):
    import news_poll_worker as worker

    record = profile_record()
    activation = activation_for(record)
    fixture, http = make_http(status=302, body=b"",
                              headers={"location": "http://127.0.0.1/admin"})
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: snapshot())
    seen = {}

    def commit(connection, **kwargs):
        seen.update(kwargs)
        return {"revision": 1}

    monkeypatch.setattr(worker, "commit_source_poll_outcome", commit)
    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        activation_fence=lambda: nullcontext(activation), connection=LockConnection(), http=http,
        raw_store=object(), root=ROOT, collector=collectors.collect_web, now=lambda: NOW,
    )
    http.close()
    assert result["status"] == "failed" and result["error_code"] == "SOURCE_URL_FORBIDDEN"
    assert len(fixture.requests) == 1
    assert seen["raw_pages"] == []
    assert result["cursor_revision"] == 0


@pytest.mark.parametrize("redirect_status", [200, 304])
def test_worker_rejects_public_redirect_outside_registered_source_url(
        monkeypatch, tmp_path, redirect_status):
    import news_poll_worker as worker

    record = profile_record()
    activation = activation_for(record)
    requests = []

    def transport(request):
        requests.append(request)
        if request.headers.get("host") == "feed.example.test":
            return httpx.Response(302, headers={
                "location": "https://mirror.example.test/rss"
            }, request=request)
        return httpx.Response(redirect_status,
                              content=FEED if redirect_status == 200 else b"",
                              request=request)

    http = network.SafeHTTP(
        transport=httpx.MockTransport(transport),
        resolver=lambda host, port, **kwargs: [
            (None, None, None, None, ("93.184.216.34", port))
        ],
    )
    raw = C05RawAssetAdapter(
        VolumeAssetStore(tmp_path / "c05-redirect"),
        principal={"subject": "news-worker", "write_scopes": ["source"],
                   "read_scopes": ["source"]},
    )
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: snapshot())
    committed = {}
    monkeypatch.setattr(worker, "commit_source_poll_outcome",
                        lambda connection, **kwargs: committed.update(kwargs) or {"revision": 1})
    monkeypatch.setattr(worker, "commit_legacy_poll_batch",
                        lambda *args, **kwargs: pytest.fail("redirected content must not advance cursor"))

    def collector(_source, _cursor, client, _root):
        client.get(FEED_URL)
        return [], {}

    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        activation_fence=lambda: nullcontext(activation), connection=LockConnection(), http=http,
        raw_store=raw, root=ROOT, collector=collector, now=lambda: NOW,
    )
    http.close()

    assert result["status"] == "failed" and result["error_code"] == "SOURCE_URL_CHANGED"
    assert len(requests) == 2
    if redirect_status == 200:
        assert len(committed["raw_pages"]) == 1
        assert committed["raw_pages"][0]["observation"]["url"] == "https://mirror.example.test/rss"
        assert committed["raw_pages"][0]["observation"]["completeness"] == "unknown"
    else:
        assert committed["raw_pages"] == []
    assert result["cursor_revision"] == 0


def test_item_url_must_match_the_approved_source_origin_and_path_scope():
    from max_postiz_agent.collectors import validate_item_source_url
    from max_postiz_agent.config import AgentError

    validate = validate_item_source_url
    source = {
        "article_url_policy": {
            "origin": "https://news.example.test",
            "path_prefixes": ["/spb", "/lenoblast/news"],
        },
    }

    assert validate(source, "https://news.example.test/spb/event-1") == (
        "https://news.example.test/spb/event-1"
    )
    assert validate(source, "https://news.example.test/lenoblast/news") == (
        "https://news.example.test/lenoblast/news"
    )
    for outside in (
        "https://mirror.example.test/spb/event-1",
        "https://news.example.test/newspaper/event-1",
        "https://news.example.test/other/event-1",
        "https://news.example.test/spb/../outside",
        "https://news.example.test/spb/%2e%2e/outside",
        "https://news.example.test/spb%2foutside/event-1",
        "https://news.example.test/spb%5coutside/event-1",
    ):
        with pytest.raises(AgentError) as error:
            validate(source, outside)
        assert error.value.code == "SOURCE_ARTICLE_URL_OUTSIDE_POLICY"

    catch_all = {
        "article_url_policy": {
            "origin": "https://news.example.test",
            "path_prefixes": ["/"],
        },
    }
    with pytest.raises(AgentError) as error:
        validate(catch_all, "https://news.example.test/spb/event-1")
    assert error.value.code == "SOURCE_ARTICLE_URL_OUTSIDE_POLICY"


def test_item_url_without_source_scope_policy_fails_closed():
    from max_postiz_agent.collectors import validate_item_source_url
    from max_postiz_agent.config import AgentError

    with pytest.raises(AgentError) as error:
        validate_item_source_url(
            {"url": "https://news.example.test/rss"},
            "https://news.example.test/spb/event-1",
        )
    assert error.value.code == "SOURCE_ARTICLE_URL_POLICY_REQUIRED"


def test_ingest_rejects_item_url_outside_approved_scope_before_database_access():
    from types import SimpleNamespace

    from max_postiz_agent.collectors import Item
    from max_postiz_agent.config import AgentError
    from max_postiz_agent.service import Service

    source = {
        "enabled": True,
        "rights": {"verified": True},
        "purpose": "news",
        "language_hint": "ru",
        "type": "rss",
        "max_items_per_run": 10,
        "article_url_policy": {
            "origin": "https://news.example.test",
            "path_prefixes": ["/spb"],
        },
        "channel_ids": [],
        "interval_seconds": 3600,
    }

    class ForbiddenSession:
        def __call__(self):
            pytest.fail("out-of-scope item must be rejected before database access")

    service = Service.__new__(Service)
    service.settings = SimpleNamespace(source=lambda _source_id: source)
    service.db = SimpleNamespace(session=ForbiddenSession())
    service.editor = SimpleNamespace(mode="dry_run")
    item = Item(
        external_id="foreign-1",
        title="Российская городская новость",
        text="Сегодня городской комитет сообщил о решении для жителей Петербурга.",
        url="https://news.example.test/other/event-1",
        published_at=1_798_000_000,
        language="ru",
    )

    with pytest.raises(AgentError) as error:
        service.ingest("spb-feed", [item])
    assert error.value.code == "SOURCE_ARTICLE_URL_OUTSIDE_POLICY"


def test_worker_304_commits_not_modified_without_raw_asset(monkeypatch):
    import news_poll_worker as worker

    record = profile_record()
    activation = activation_for(record)
    current = snapshot()
    current["cursor"] = {"etag": '"feed-v1"', "last_modified": None}
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: current)
    committed = {}
    monkeypatch.setattr(worker, "commit_source_poll_outcome",
                        lambda connection, **kwargs: committed.update(kwargs) or {"revision": 1})
    fixture, http = make_http(status=304, body=b"")
    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        activation_fence=lambda: nullcontext(activation), connection=LockConnection(), http=http,
        raw_store=object(), root=ROOT, collector=collectors.collect_web, now=lambda: NOW,
    )
    http.close()
    assert result["status"] == "not_modified"
    assert committed["state"]["last_outcome"] == "not_modified"
    assert committed["activation_revision"] == activation["activation_revision"]
    assert committed["profile_revision"] == activation["profile_revision"] == record["revision"]
    assert fixture.requests[0].headers.get("If-None-Match") == '"feed-v1"'


def test_worker_does_not_commit_304_after_activation_changes(monkeypatch):
    import news_poll_worker as worker

    record = profile_record()
    activation = activation_for(record)
    current = snapshot()
    current["cursor"] = {"etag": '"feed-v1"', "last_modified": None}
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: current)
    commits = []
    monkeypatch.setattr(worker, "commit_source_poll_outcome",
                        lambda *args, **kwargs: commits.append(kwargs))
    calls = iter((activation, {**activation, "activation_revision": 2, "state": "paused",
                               "source_ids": []}))
    fixture, http = make_http(status=304, body=b"")
    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: next(calls),
        activation_fence=lambda: nullcontext({**activation, "activation_revision": 2, "state": "paused",
                                             "source_ids": []}),
        connection=LockConnection(), http=http,
        raw_store=object(), root=ROOT, collector=collectors.collect_web, now=lambda: NOW,
    )
    http.close()
    assert result["status"] == "activation_changed"
    assert fixture.requests and commits == []


def test_worker_does_not_commit_fetched_batch_when_pause_wins_before_fence(monkeypatch, tmp_path):
    import news_poll_worker as worker

    record = profile_record()
    activation = activation_for(record)
    paused = {**activation, "activation_revision": 2, "state": "paused", "source_ids": []}
    fixture, http = make_http()
    raw = C05RawAssetAdapter(
        VolumeAssetStore(tmp_path / "c05-fence"),
        principal={"subject": "news-worker", "write_scopes": ["source"],
                   "read_scopes": ["source"]},
    )
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: snapshot())
    monkeypatch.setattr(worker, "commit_legacy_poll_batch",
                        lambda *args, **kwargs: pytest.fail("paused batch must not commit"))

    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        activation_fence=lambda: nullcontext(paused),
        connection=LockConnection(), http=http, raw_store=raw, root=ROOT,
        collector=collectors.collect_web, now=lambda: NOW,
    )
    http.close()

    assert result["status"] == "activation_changed"
    assert result["raw_receipts_retained"] == 1
    assert len(fixture.requests) == 1


@pytest.mark.parametrize(("issuer_status", "reason_code", "expected_status", "expected_error"), [
    ("lease_unknown", "POLL_ADMISSION_RECEIPT_READBACK_INVALID",
     "lease_unknown", "POLL_ADMISSION_RECEIPT_READBACK_INVALID"),
    ("STORAGE_ADMISSION_DENIED", "STORAGE_ADMISSION_DENIED",
     "storage_blocked", "STORAGE_ADMISSION_DENIED"),
])
def test_worker_preserves_issuer_lease_unknown_and_fails_closed_on_denial(
        monkeypatch, issuer_status, reason_code, expected_status, expected_error):
    import news_poll_worker as worker

    record = profile_record()
    activation = activation_for(record)
    current_snapshot = snapshot()
    monkeypatch.setattr(worker, "load_source_poll_snapshot",
                        lambda *_args, **_kwargs: current_snapshot)
    fixture, http = make_http()
    issued_requests = []

    def request_admission(**request):
        issued_requests.append(request)
        return {
            "status": issuer_status,
            "assertion_id": None,
            "request_id": request["request_id"],
            "admission_state": None,
            "reason_code": reason_code,
        }

    def forbidden_lease(**_request):
        pytest.fail("a non-issued assertion must not start a poll lease")

    def forbidden_collect(*_args, **_kwargs):
        pytest.fail("a non-issued assertion must not fetch or parse source data")

    def poll_once():
        return poll_activated_source(
            profile_record=record, activation=activation, source_id="feed-one",
            activation_reader=lambda: activation,
            poll_lease_begin=forbidden_lease, poll_admission_request=request_admission,
            activation_fence=lambda: nullcontext(activation),
            connection=LockConnection(), http=http, raw_store=object(), root=ROOT,
            collector=forbidden_collect, now=lambda: NOW,
        )

    first = poll_once()
    second = poll_once()
    first_id, second_id = (request["poll_id"] for request in issued_requests)
    assert first_id == second_id

    current_snapshot["poll_revision"] += 1
    third = poll_once()
    third_id = issued_requests[-1]["poll_id"]
    http.close()

    assert first["status"] == second["status"] == third["status"] == expected_status
    assert first["error_code"] == second["error_code"] == third["error_code"] == expected_error
    assert first["source_id"] == second["source_id"] == third["source_id"] == "feed-one"
    assert len(issued_requests) == 3
    assert all(request["poll_id"] == request["request_id"] for request in issued_requests)
    assert third_id != first_id
    assert fixture.requests == []
    if issuer_status == "lease_unknown":
        assert first["poll_id"] == second["poll_id"] == first_id
        assert third["poll_id"] == third_id
    else:
        assert all("poll_id" not in result for result in (first, second, third))

@pytest.mark.parametrize("scenario", ["matching", "changed", "duplicate-link", "redirected"])
def test_worker_binds_47news_canonical_terms_and_original_raw_receipt(monkeypatch, tmp_path, scenario):
    canonical = (b'<div class="centerblock p20 m20"><h2 class="header">Terms</h2>'
                 b'<div><p><a href="/rules">Synthetic summary rights.</a></p></div></div>')
    legal_html = canonical
    if scenario == "changed":
        legal_html = canonical.replace(b"/rules", b"/changed-rules")
    elif scenario == "duplicate-link":
        legal_html = canonical.replace(b'href="/rules"', b'href="/different" href="/rules"')
    terms = b'<div id="content"><section class="centercol">' + legal_html + b'</section></div>'
    terms += b'<footer>Ads and metadata are outside the pinned legal block</footer>'
    feed_url = "https://47news.ru/rss/"
    terms_url = "https://47news.ru/pages/14/"
    _check_bound_terms(monkeypatch, tmp_path, scenario, feed_url, terms_url, "47news-terms-html-v1", terms, canonical)


@pytest.mark.parametrize("scenario", ["matching", "changed", "duplicate", "changed-footer", "missing", "redirected"])
def test_worker_binds_pro_volhov_canonical_terms_and_original_raw_receipt(monkeypatch, tmp_path, scenario):
    article = b'<article id="post-3"><p>Terms</p></article>'
    footer = ('<div class="footer-bottom text-center"><div class="footerbottom-widget">'
              '<div id="block-17" class="widget_block"><p>ссылка на pro-volhov.ru обязательна.</p>'
              '</div></div></div><footer class="copyright">Rights</footer>').encode()
    canonical = b"pro-volhov-terms-html-v1\0" + article + b"\0" + footer
    terms = b"<aside>Latest headlines</aside>" + article + footer
    if scenario == "changed":
        terms = terms.replace(b"Terms", b"New terms")
    elif scenario == "changed-footer":
        terms = terms.replace(b"Rights", b"Other rights")
    elif scenario == "duplicate":
        terms += footer
    elif scenario == "missing":
        terms = article
    feed_url = "https://pro-volhov.ru/feed/"
    terms_url = "https://pro-volhov.ru/privacy-policy/"
    _check_bound_terms(monkeypatch, tmp_path, scenario, feed_url, terms_url, "pro-volhov-terms-html-v1", terms, canonical)


@pytest.mark.parametrize("region", ["47", "78"])
@pytest.mark.parametrize("scenario", ["matching", "changed", "duplicate", "missing", "redirected"])
def test_mchs_regional_terms(monkeypatch, tmp_path, scenario, region):
    terms_url = f"https://{region}.mchs.gov.ru/deyatelnost/press-centr/novosti"
    block = ('<p class="footer-copyright"><span>Все материалы сайта доступны по лицензии: '
             '<a href="https://creativecommons.org/licenses/by/4.0/deed.ru">'
             'Creative Commons «Attribution» 4.0</a> Всемирная</span></p>').encode()
    canonical = b"mchs-regional-cc-by-v1\0" + block + b"\0" + block
    terms = block + b"<aside>Latest headlines</aside>" + block
    if scenario == "changed":
        terms = terms.replace(b"/by/", b"/by-nc/", 1)
    elif scenario == "duplicate":
        terms += block
    elif scenario == "missing":
        terms = block
    _check_bound_terms(monkeypatch, tmp_path, scenario, terms_url + "/rss", terms_url,
                       "mchs-regional-cc-by-v1", terms, canonical)


def _check_bound_terms(monkeypatch, tmp_path, scenario, feed_url, terms_url, terms_format, terms, canonical):
    from urllib.parse import urlsplit
    import news_poll_worker as worker

    feed_path = urlsplit(feed_url).path
    terms_path = urlsplit(terms_url).path
    origin = "https://" + urlsplit(feed_url).netloc
    terms_hash = hashlib.sha256(canonical).hexdigest()
    raw_hash = hashlib.sha256(terms).hexdigest()
    record = profile_record()
    source = record["config"]["sources"][0]
    prefix = terms_path + "/" if terms_format == "mchs-regional-cc-by-v1" else "/articles/"
    source.update(url=feed_url, article_url_policy={"origin": origin, "path_prefixes": [prefix]})
    source["rights"].update(license_url=terms_url, license_terms_sha256=terms_hash,
                            license_terms_format=terms_format, evidence_hashes=[terms_hash])
    _, record["revision"] = canonical_config(record["config"])
    activation = activation_for(record)
    requests = []

    def respond(request):
        requests.append(request.url.path)
        if request.url.path == terms_path and scenario == "redirected":
            return httpx.Response(302, headers={"location": terms_url + "moved/"}, request=request)
        if request.url.path != feed_path:
            return httpx.Response(200, content=terms, request=request)
        article = FEED.replace(b"https://news.example.test/1", (origin + prefix + "1/").encode())
        return httpx.Response(200, content=article, request=request)

    http = network.SafeHTTP(
        transport=httpx.MockTransport(respond),
        resolver=lambda host, port, **kwargs: [(None, None, None, None, ("93.184.216.34", port))],
    )
    raw = C05RawAssetAdapter(
        VolumeAssetStore(tmp_path / "c05-rss"),
        principal={"subject": "news-worker", "write_scopes": ["source"], "read_scopes": ["source"]},
    )
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: snapshot())
    seen = {}

    def commit(connection, **kwargs):
        seen.update(kwargs)
        if "state" in kwargs:
            return {"revision": 1}
        return {"page": {"cursor_revision": 1}, "candidates": [], "poll": {"revision": 1}}

    monkeypatch.setattr(worker, "commit_legacy_poll_batch", commit)
    monkeypatch.setattr(worker, "commit_source_poll_outcome", commit)
    try:
        result = poll_activated_source(
            profile_record=record, activation=activation, source_id="feed-one",
            activation_reader=lambda: activation, activation_fence=lambda: nullcontext(activation),
            connection=LockConnection(), http=http, raw_store=raw, root=ROOT,
            collector=collectors.collect_web, now=lambda: NOW,
        )
    finally:
        http.close()

    observed_terms = seen["raw_pages"][0]
    assert observed_terms["receipt"]["sha256"] == raw_hash != terms_hash
    assert observed_terms["observation"]["raw_hash"] == "sha256:" + raw_hash
    if scenario == "matching":
        assert requests == [terms_path, feed_path]
        assert result["status"] == "success"
        assert observed_terms["observation"]["license_terms"] == {
            "format": terms_format, "sha256": terms_hash,
        }
        assert seen["raw_pages"][-1]["observation"]["url"] == feed_url
    else:
        assert feed_path not in requests
        assert result["status"] == "failed"
        assert result["error_code"] == (
            "SOURCE_LICENSE_URL_CHANGED" if scenario == "redirected" else "SOURCE_LICENSE_TERMS_CHANGED"
        )
        assert "license_terms" not in observed_terms["observation"]


def test_max_missing_last_detail_keeps_first_receipt(monkeypatch, tmp_path):
    import news_poll_worker as worker
    from max_postiz_agent.config import AgentError

    channel = "https://max.ru/daily"
    source = profile_record()["config"]["sources"][0]
    source.update(kind="html", url=channel,
                  article_url_policy={"origin": "https://max.ru", "path_prefixes": ["/daily/"]})
    source["collector"]["extraction_profile"] = "max_public_v1"
    record = profile_record(source)
    activation = activation_for(record)
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *a, **k: snapshot())
    raw = C05RawAssetAdapter(VolumeAssetStore(tmp_path / "c05"), principal={
        "subject": "news-worker", "write_scopes": ["source"], "read_scopes": ["source"]})
    seen = {}

    class HTTP:
        def get(self, url, headers=None):
            stamp = '<time class="date" datetime="2026-12-17T20:15:00Z"></time>'
            if url == channel:
                body = "".join(f'<div class="channel-posts__item"><a class="channel-post" '
                               f'href="{channel}/{mid}">{stamp}<p class="channel-post__content">'
                               'News...</p></a></div>' for mid in ("ABC123", "DEF456"))
            elif url.endswith("ABC123"):
                body = f'<link rel="canonical" href="{url}">{stamp}<p class="paragraph">News today</p>'
            else:
                raise AgentError("SOURCE_HTTP_404")
            return 200, body.encode(), {}, url

    def commit(connection, **kwargs):
        seen.update(kwargs)
        return {"page": {"cursor_revision": 1}, "candidates": kwargs["items"], "poll": {"revision": 1}}

    monkeypatch.setattr(worker, "commit_legacy_poll_batch", commit)
    result = poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation, activation_fence=lambda: nullcontext(activation),
        connection=LockConnection(), http=HTTP(), raw_store=raw, root=ROOT, now=lambda: NOW,
    )
    assert result["status"] == "success" and result["candidates"] == 1
    assert [p["observation"]["url"] for p in seen["raw_pages"]] == [channel, channel + "/ABC123"]


def test_parked_feed_uses_unconditional_poll_and_keeps_good_neighbours(monkeypatch, tmp_path):
    import news_poll_worker as worker

    record = profile_record()
    config = record["config"]
    config["topics"]["languages"] = ["ru"]
    config["pipeline"] = {"translation": "none", "independent_review": "required"}
    config["sources"][0]["collector"]["language_hint"] = "ru"
    _, record["revision"] = canonical_config(config)
    activation = activation_for(record)
    previous = snapshot()
    previous["cursor"] = {"etag": "old"}
    previous["poll_state"].update(last_outcome="failure", consecutive_failures=3,
                                  last_error_code="LEGACY_ITEM_TEXT_INVALID")
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: previous)
    _, http = make_http()
    raw = C05RawAssetAdapter(VolumeAssetStore(tmp_path / "c05"), principal={
        "subject": "news-worker", "write_scopes": ["source"], "read_scopes": ["source"]})
    seen = {}

    def parse(source, cursor, client, root):
        assert cursor == {}
        client.get(FEED_URL)
        return [collectors.Item(str(i), "Заголовок", body, "https://news.example.test/1",
                                NOW - 60, "ru")
                for i, body in enumerate(["Первый", "", "Последний"])], {"etag": "new"}

    def commit(connection, **kwargs):
        seen.update(kwargs)
        return {"page": {"cursor_revision": 1}, "candidates": kwargs["items"], "poll": {"revision": 1}}

    monkeypatch.setattr(worker, "commit_legacy_poll_batch", commit)
    try:
        result = poll_activated_source(
            profile_record=record, activation=activation, source_id="feed-one",
            activation_reader=lambda: activation, activation_fence=lambda: nullcontext(activation),
            connection=LockConnection(), http=http, raw_store=raw, root=ROOT, collector=parse,
            now=lambda: NOW,
        )
    finally:
        http.close()
    assert result["status"] == "success"
    assert result["items_seen"] == 3 and result["candidates"] == 2
    assert seen["poll_state"]["item_rejected"] == {"LEGACY_ITEM_TEXT_INVALID": [2]}
    assert seen["poll_state"]["consecutive_failures"] == 0


@pytest.mark.parametrize("section,keep,ru,success", [
    (b"/video/story", True, True, True),
    (b"/video/story", False, True, False),
    (b"/video/story", True, False, False),
    (b"/1/%2e%2e/story", True, True, False),
    (b"https://other.example.test/story", True, True, False),
])
def test_rss_section_isolation(monkeypatch, tmp_path, section, keep, ru, success):
    import news_poll_worker as worker

    record = profile_record()
    config = record["config"]
    if ru:
        config["topics"]["languages"] = ["ru"]
        config["pipeline"] = {"translation": "none", "independent_review": "required"}
        config["sources"][0]["collector"]["language_hint"] = "ru"
        _, record["revision"] = canonical_config(config)
    activation = activation_for(record)
    url = section if section.startswith(b"https:") else b"https://news.example.test" + section
    skipped = b"<item><title>Other</title><link>" + url + b"</link></item>"
    bad = b"<item><guid>short</guid><title>Short</title><link>https://news.example.test/1/b</link></item>"
    body = FEED.replace(b"<item>", skipped + bad + b"<item>") if keep else (
        FEED.split(b"<item>")[0] + skipped + b"</channel></rss>")
    _, http = make_http(body=body)
    raw = C05RawAssetAdapter(VolumeAssetStore(tmp_path / "c05"), principal={
        "subject": "news-worker", "write_scopes": ["source"], "read_scopes": ["source"]})
    seen = {}
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *args, **kwargs: snapshot())
    monkeypatch.setattr(worker, "commit_source_poll_outcome", lambda *a, **kw: {"revision": 1})

    def commit(connection, **kwargs):
        seen.update(kwargs)
        return {"page": {"cursor_revision": 1}, "candidates": kwargs["items"], "poll": {"revision": 1}}

    monkeypatch.setattr(worker, "commit_legacy_poll_batch", commit)
    try:
        result = poll_activated_source(
            profile_record=record, activation=activation, source_id="feed-one",
            activation_reader=lambda: activation, activation_fence=lambda: nullcontext(activation),
            connection=LockConnection(), http=http, raw_store=raw, root=ROOT, now=lambda: NOW,
        )
    finally:
        http.close()
    if not success:
        assert not seen and result["error_code"] == "SOURCE_ARTICLE_URL_OUTSIDE_POLICY"
        return
    assert result["status"] == "success"
    assert result["items_seen"] == 3 and result["candidates"] == 1
    assert seen["poll_state"]["item_rejected"] == {
        "SOURCE_ARTICLE_URL_OUTSIDE_POLICY": [1], "LEGACY_ITEM_TEXT_INVALID": [2],
    }
    assert seen["items"][0].url == "https://news.example.test/1"
