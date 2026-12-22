"""Long-running, poll-only NEWS process wrapper around one-shot worker calls."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import importlib.metadata
from ipaddress import ip_address
import json
import os
import re
import time
from pathlib import Path
import stat
from typing import Any, Callable
from urllib.parse import urlsplit

from artifact_raw_adapter import C05RawAssetAdapter
from artifact_store import VolumeAssetStore
from news_poll_worker import load_poll_authorization, poll_activated_source


def _validate_relay_route(config: Any) -> dict[str, Any]:
    """Validate one exact route without opening a client or sending a request."""
    from max_postiz_agent.network import validate_url

    if (
        not isinstance(config, dict)
        or set(config) - {"max_preview_links"} != {"socket", "address", "urls"}
        or ("max_preview_links" in config and config["max_preview_links"] is not True)
        or not isinstance(config["urls"], list)
        or not 1 <= len(config["urls"]) <= 16
        or any(
            not isinstance(url, str)
            or not url.startswith("https://")
            or ("max_preview_links" in config and not re.fullmatch(
                r"https://max\.ru/[A-Za-z0-9_]{3,64}", url))
            or urlsplit(url).port not in (None, 443)
            for url in config["urls"]
        )
    ):
        raise ValueError("NEWS_SOURCE_RELAY_CONFIG_INVALID")
    hosts = {validate_url(url, resolve=False)[0] for url in config["urls"]}
    address = ip_address(config["address"])
    socket_path = Path(config["socket"])
    if (
        len(hosts) != 1
        or not address.is_global
        or not socket_path.is_absolute()
        or socket_path.resolve(strict=True) != socket_path
        or not stat.S_ISSOCK(socket_path.stat().st_mode)
    ):
        raise ValueError("NEWS_SOURCE_RELAY_CONFIG_INVALID")
    return {
        "urls": frozenset(config["urls"]),
        "max_preview_links": config.get("max_preview_links", False),
        "host": hosts.pop(),
        "address": address,
        "socket_path": socket_path,
    }


def _parse_relay_policy(policy_bytes: bytes) -> list[dict[str, Any]]:
    """Parse and validate the policy with the same rules used by the poll client."""
    try:
        config = json.loads(policy_bytes)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("NEWS_SOURCE_RELAY_CONFIG_INVALID") from None
    routes = config.get("routes") if isinstance(config, dict) and set(config) == {"routes"} else [config]
    if not isinstance(routes, list) or not 1 <= len(routes) <= 100:
        raise ValueError("NEWS_SOURCE_RELAY_CONFIG_INVALID")
    validated = []
    seen_urls = set()
    for route in routes:
        fallback = None
        if isinstance(route, dict) and "fallback" in route:
            route = route.copy()
            alternate = route.pop("fallback")
            if ("max_preview_links" in route or not isinstance(alternate, dict)
                    or set(alternate) != {"address", "socket"}):
                raise ValueError("NEWS_SOURCE_RELAY_CONFIG_INVALID")
            fallback = _validate_relay_route({**alternate, "urls": route.get("urls")})
        parsed = _validate_relay_route(route)
        if fallback:
            if parsed["socket_path"] == fallback["socket_path"]:
                raise ValueError("NEWS_SOURCE_RELAY_CONFIG_INVALID")
            parsed["fallback"] = fallback
        if seen_urls & parsed["urls"]:
            raise ValueError("NEWS_SOURCE_RELAY_URL_DUPLICATE")
        seen_urls.update(parsed["urls"])
        validated.append(parsed)
    return validated


def _check_forbidden_response(response):
    """Classify a bounded 403 before SafeHTTP discards its body."""
    from max_postiz_agent.config import AgentError

    limit = 262144
    try:
        # The client requests identity encoding. Do not retry opaque error bodies.
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            raise ValueError("SOURCE_403_UNCLASSIFIED")
        if int(response.headers.get("content-length", "0")) > limit:
            raise ValueError("SOURCE_PAGE_TOO_LARGE")
        body = bytearray()
        chunks = [response.content] if response.is_stream_consumed else response.iter_raw()
        for chunk in chunks:
            if len(body) + len(chunk) > limit:
                raise ValueError("SOURCE_PAGE_TOO_LARGE")
            body.extend(chunk)
        from news_source_recovery import page_gate
        page_gate(bytes(body))
    except (ValueError, RecursionError) as exc:
        code = str(exc)
        if code not in {"SOURCE_CAPTCHA_REQUIRED", "SOURCE_AUTH_REQUIRED", "SOURCE_PAYWALL_SUSPECTED",
                        "SOURCE_CHALLENGE_UNRESOLVED", "SOURCE_PAGE_TOO_LARGE"}:
            code = "SOURCE_403_UNCLASSIFIED"
        raise AgentError(code) from None


class _RelaySourceHTTP:
    """Keep HTTPS verification on the original hostname over a private socket."""

    def __init__(self, route: dict[str, Any]):
        self.urls = route["urls"]
        self.host = route["host"]
        self.address = route["address"]
        self.socket_path = route["socket_path"]
        self.max_preview_links = route.get("max_preview_links", False)
        self.current_posts = {}
        self.http = None
        self.closed = False

    def _open(self):
        import httpx
        from max_postiz_agent.network import SafeHTTP

        # Keep the resolver independent of the client that owns it.
        expected_host, address = self.host, self.address

        def resolver(host, port, **_kwargs):
            if host != expected_host or port != 443:
                raise OSError("NEWS_SOURCE_RELAY_DESTINATION_DENIED")
            return [(None, None, None, None, (str(address), port))]

        self.http = SafeHTTP(
            redirects=0, resolver=resolver, transport=httpx.HTTPTransport(uds=str(self.socket_path), trust_env=False),
        )

        self.http.client.headers["Accept-Encoding"] = "identity"
        self.http.client.event_hooks["response"].append(self._technical_status)

    @staticmethod
    def _technical_status(response):
        from max_postiz_agent.config import AgentError

        if (response.status_code in {404, 410} and response.request.headers.get("host") == "max.ru"
                and re.fullmatch(rb"/[A-Za-z0-9_]{3,64}/[A-Za-z0-9_-]{5,128}",
                                 response.request.url.raw_path)):
            raise AgentError(f"SOURCE_HTTP_{response.status_code}")
        if response.status_code == 403:
            _check_forbidden_response(response)
        if response.status_code in {500, 502, 503, 504}:
            error = AgentError(f"SOURCE_HTTP_{response.status_code}")
            error.retry_after = response.headers.get("retry-after", "")[:128]
            raise error

    def get(self, url, headers=None):
        from max_postiz_agent.config import AgentError

        if self.closed or (url not in self.urls and url not in self.current_posts.get(url.rpartition("/")[0], ())):
            raise AgentError("NEWS_SOURCE_RELAY_URL_DENIED")
        if self.http is None:
            self._open()
        if not self.max_preview_links or url not in self.urls:
            return self.http.get(url, headers)
        from news_public_channel import _preview

        self.current_posts.pop(url, None)
        result = self.http.get(url, headers)
        status, content, _, final = result
        if status == 200 and final == url:
            try:
                rows, _ = _preview("max", url.rsplit("/", 1)[1], content, "max-preview")
            except (ValueError, OverflowError):
                # Keep the access list empty. RawCaptureHTTP must persist the
                # response before the normal parser reports the rejection.
                return result
            self.current_posts[url] = frozenset(row["url"] for row in rows)
        return result

    def close(self):
        self.closed = True
        self.current_posts.clear()
        if self.http is not None:
            self.http.close()
            self.http = None


class _RelaySourceRoutes:
    """Route exact HTTPS URLs to independently configured private sockets."""

    def __init__(self, policy_bytes: bytes):
        self.relays = []
        self.by_url = {}
        self.fallback = {}
        try:
            for route in _parse_relay_policy(policy_bytes):
                relay = _RelaySourceHTTP(route)
                self.relays.append(relay)
                self.by_url.update(dict.fromkeys(relay.urls, relay))
                if "fallback" in route:
                    alternate = _RelaySourceHTTP(route["fallback"])
                    self.relays.append(alternate)
                    self.fallback.update(dict.fromkeys(relay.urls, alternate))
        except Exception:
            self.close()
            raise

    def get(self, url, headers=None):
        from max_postiz_agent.config import AgentError

        relay = self.by_url.get(url)
        if relay is None:
            parent = self.by_url.get(url.rpartition("/")[0])
            if parent is not None and parent.max_preview_links:
                relay = parent
        if relay is None:
            raise AgentError("NEWS_SOURCE_RELAY_URL_DENIED")
        # Adapted from news_intake/http_access.py (ee9853d). Only a pinned
        # alternate for the identical URL. Never retry a policy or content denial.
        try:
            return relay.get(url, headers)
        except AgentError as exc:
            alternate = self.fallback.get(url)
            technical = {"SOURCE_NETWORK_FAILED", "SOURCE_ACCESS_TIMEOUT",
                         "SOURCE_HTTP_500", "SOURCE_HTTP_502", "SOURCE_HTTP_503", "SOURCE_HTTP_504"}
            code = exc.code
            if alternate is None or getattr(exc, "retry_after", "") or code not in technical | {"SOURCE_TRANSPORT_ERROR"}:
                raise
            if exc.code == "SOURCE_TRANSPORT_ERROR":
                import httpx
                import ssl

                cause = exc.__cause__
                if not isinstance(cause, (httpx.ConnectError, httpx.TimeoutException)):
                    raise
                while cause is not None:
                    if isinstance(cause, ssl.SSLError):
                        raise
                    cause = cause.__cause__
        return alternate.get(url, headers)

    def close(self):
        for relay in self.relays:
            relay.close()


def _source_http():
    """Fetch only the exact registered feed or terms URL."""
    from max_postiz_agent.network import SafeHTTP

    config = os.environ.get("EDITORIAL_SOURCE_HTTPS_RELAY_CONFIG_FILE")
    expected = os.environ.get("EDITORIAL_SOURCE_HTTPS_RELAY_POLICY_SHA256")
    if config is not None or expected is not None:
        return _RelaySourceRoutes(_read_pinned_relay_policy(config))
    return SafeHTTP(redirects=0)


def _read_pinned_relay_policy(path_value: str | None = None) -> bytes:
    """Read the mounted relay policy once and require its launch-lock SHA pin."""
    path_value = path_value or os.environ.get("EDITORIAL_SOURCE_HTTPS_RELAY_CONFIG_FILE")
    expected = os.environ.get("EDITORIAL_SOURCE_HTTPS_RELAY_POLICY_SHA256")
    if not isinstance(path_value, str) or not path_value:
        raise RuntimeError("NEWS_SOURCE_RELAY_POLICY_PATH_MISSING")
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise RuntimeError("NEWS_SOURCE_RELAY_POLICY_PIN_INVALID")
    path = Path(path_value)
    if not path.is_absolute():
        raise RuntimeError("NEWS_SOURCE_RELAY_POLICY_PATH_INVALID")
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError:
        raise RuntimeError("NEWS_SOURCE_RELAY_POLICY_UNAVAILABLE") from None
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise RuntimeError("NEWS_SOURCE_RELAY_POLICY_INVALID")
        chunks = []
        total = 0
        while True:
            chunk = os.read(descriptor, min(65536, 262145 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > 262144:
                raise RuntimeError("NEWS_SOURCE_RELAY_POLICY_TOO_LARGE")
            chunks.append(chunk)
        policy_bytes = b"".join(chunks)
    finally:
        os.close(descriptor)
    if hashlib.sha256(policy_bytes).hexdigest() != expected:
        raise RuntimeError("NEWS_SOURCE_RELAY_POLICY_SHA256_MISMATCH")
    return policy_bytes


def _validate_relay_policy_at_startup() -> None:
    """Reject partial relay setup and validate a configured policy before work."""
    config = os.environ.get("EDITORIAL_SOURCE_HTTPS_RELAY_CONFIG_FILE")
    expected = os.environ.get("EDITORIAL_SOURCE_HTTPS_RELAY_POLICY_SHA256")
    if config is None and expected is None:
        return
    _parse_relay_policy(_read_pinned_relay_policy(config))


def _read_secret(env_name: str) -> str:
    value = os.environ.get(env_name)
    if not value:
        raise RuntimeError(f"{env_name}_MISSING")
    path = Path(value)
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"{env_name}_INVALID")
    secret = path.read_text(encoding="utf-8").strip()
    if not secret or "\n" in secret or "\r" in secret:
        raise RuntimeError(f"{env_name}_INVALID")
    return secret


def _validate_runtime(instance_id: str, tick_seconds: int, max_concurrency: int) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise ValueError("EDITORIAL_INSTANCE_ID_INVALID")
    if type(tick_seconds) is not int or not 5 <= tick_seconds <= 300:
        raise ValueError("EDITORIAL_POLL_TICK_INVALID")
    if type(max_concurrency) is not int or not 1 <= max_concurrency <= 16:
        raise ValueError("EDITORIAL_POLL_MAX_CONCURRENCY_INVALID")


def _reconcile_busy_source(instance_id, source_id, control_connect, news_connect):
    """Match a committed NEWS result only. Never fetch, abort or advance a cursor here."""
    from news_poll_reconciliation import reconcile_poll_lease
    from news_poll_worker import _poll_lock

    scope = {"instance_id": instance_id, "source_id": source_id}
    try:
        # The previous poll transaction is closed. Take the normal worker
        # lock on a fresh session before looking up the durable attempt.
        with news_connect() as news:
            if not _poll_lock(news, **scope, acquire=True):
                return {"status": "worker_active"}
            try:
                with control_connect() as control:
                    rows = control.execute(
                        "SELECT poll_id::text FROM editorial_control.source_poll_leases "
                        "WHERE instance_id=%s AND source_id=%s AND state='active' LIMIT 2",
                        (instance_id, source_id),
                    ).fetchall()
                    if len(rows) != 1:
                        return {"status": "no_unique_lease"}
                    return reconcile_poll_lease(
                        control, news, **scope, poll_id=rows[0][0],
                        finish_connection_factory=control_connect,
                    )
            finally:
                if not _poll_lock(news, **scope, acquire=False):
                    raise RuntimeError("POLL_LOCK_RELEASE_FAILED")
    except Exception:
        return {"status": "hold_unknown", "reason": "busy_reconciliation_unconfirmed"}


def run_cycle(
    *,
    instance_id: str,
    control_connect: Callable[[], Any],
    news_connect: Callable[[], Any],
    http_factory: Callable[[], Any],
    raw_store,
    source_root: Path,
    poll_admission_request: Callable[..., dict[str, Any]] | None = None,
    launch_max_concurrency: int | None = None,
    authorization_loader=load_poll_authorization,
    poll=poll_activated_source,
) -> list[dict[str, Any]]:
    """Run one pass for sources in the current durable polling activation."""
    with control_connect() as control:
        profile_record, activation = authorization_loader(control, instance_id)
    if activation.get("state") != "polling":
        return [{"status": "paused", "instance_id": instance_id}]

    freshness = profile_record.get("config", {}).get("freshness", {})
    max_workers = freshness.get("poll_concurrency", 1)
    if (type(launch_max_concurrency) is not int or not 1 <= launch_max_concurrency <= 16
            or type(max_workers) is not int or not 1 <= max_workers <= launch_max_concurrency):
        raise ValueError("NEWS_POLL_CONCURRENCY_INVALID")
    # This read-only hint only limits parallel load. Durable authority is
    # issued by the separate service and consumed by the DB lease function.
    from storage_admission import check_storage_admission

    admission_hint = check_storage_admission(
        "new_collection", instance_id=instance_id,
        profile=profile_record.get("config", {}).get("profile"),
    )
    if admission_hint.get("state") == "warning":
        max_workers = 1
    inbox_sources = {s["source_id"] for s in profile_record.get("config", {}).get("sources", [])
                     if s.get("kind") in ("telegram", "max")}
    source_ids = [sid for sid in activation.get("source_ids", []) if sid not in inbox_sources]

    def poll_one(source_id: str) -> dict[str, Any]:
        def current_activation():
            with control_connect() as control:
                _, current = authorization_loader(control, instance_id)
                return current

        @contextmanager
        def activation_fence():
            from registry import source_polling_commit_fence

            with control_connect() as control:
                with source_polling_commit_fence(control, instance_id) as current:
                    yield current

        def poll_lease_begin(**kwargs):
            from registry import begin_source_poll_lease

            with control_connect() as control:
                return begin_source_poll_lease(control, **kwargs)

        def poll_lease_finish(**kwargs):
            from registry import finish_source_poll_lease

            with control_connect() as control:
                return finish_source_poll_lease(control, **kwargs)

        http = http_factory()
        try:
            with news_connect() as news:
                result = poll(
                    profile_record=profile_record,
                    activation=activation,
                    source_id=source_id,
                    activation_reader=current_activation,
                    poll_lease_begin=poll_lease_begin,
                    poll_admission_request=poll_admission_request,
                    activation_fence=activation_fence,
                    connection=news,
                    http=http,
                    raw_store=raw_store,
                    root=source_root,
                )
            lease_outcome = result.pop("_lease_outcome", None)
            lease_poll_id = result.pop("_lease_poll_id", None)
            if lease_outcome is not None:
                if not isinstance(lease_poll_id, str):
                    raise RuntimeError("POLL_LEASE_RESULT_INVALID")
                poll_lease_finish(
                    instance_id=instance_id, poll_id=lease_poll_id, outcome=lease_outcome,
                )
            elif (result.get("status") == "storage_blocked"
                  and result.get("error_code") == "source_busy"
                  and result.get("source_id") == source_id):
                result["reconciliation"] = _reconcile_busy_source(
                    instance_id, source_id, control_connect, news_connect,
                )
            return result
        finally:
            http.close()

    if not source_ids:
        return []
    with ThreadPoolExecutor(max_workers=min(max_workers, len(source_ids)),
                            thread_name_prefix="news-source-poll") as executor:
        futures = [executor.submit(poll_one, source_id) for source_id in source_ids]
        # Preserve configured order even when independent source polls finish out of order.
        return [future.result() for future in futures]


def _pinned_runtime() -> None:
    import max_postiz_agent

    if (max_postiz_agent.__version__ != "0.15.28"
            or importlib.metadata.version("max-postiz-agent") != "0.15.28"):
        raise RuntimeError("PINNED_COLLECTOR_VERSION_MISMATCH")


def reconcile_poll_once(*, instance_id: str, source_id: str, poll_id: str,
                        control_dsn: str, news_dsn: str,
                        connection_factory: Callable[[str], Any] | None = None) -> dict[str, Any]:
    """Read both journals and reconcile one poll using a fresh finisher connection."""
    if connection_factory is None:
        import psycopg

        connection_factory = psycopg.connect
    from news_poll_reconciliation import reconcile_poll_lease

    with connection_factory(control_dsn) as control:
        with connection_factory(news_dsn) as news:
            return reconcile_poll_lease(
                control, news, instance_id=instance_id, source_id=source_id, poll_id=poll_id,
                finish_connection_factory=lambda: connection_factory(control_dsn),
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--event-digest", action="store_true", help="Read recent event references for editorial review")
    mode.add_argument("--preview-observation", help="Read one source-backed news item for internal review")
    mode.add_argument("--reconcile-poll", metavar="SOURCE_ID",
                      help="Reconcile one exact durable poll lease by its UUID")
    parser.add_argument("--poll-id", help="Exact durable poll UUID required with --reconcile-poll")
    parser.add_argument("--revision", help="Exact registered profile revision for the preview")
    mode.add_argument("--healthcheck", action="store_true")
    args = parser.parse_args(argv)
    if bool(args.poll_id) != bool(args.reconcile_poll):
        parser.error("--reconcile-poll and --poll-id must be supplied together")
    if bool(args.revision) != bool(args.preview_observation):
        parser.error("--preview-observation and --revision must be supplied together")
    try:
        _pinned_runtime()
        _validate_relay_policy_at_startup()
        if args.healthcheck:
            instance_id = os.environ.get("EDITORIAL_INSTANCE_ID", "")
            tick_seconds = int(os.environ.get("EDITORIAL_POLL_TICK_SECONDS", "30"))
            max_concurrency = int(os.environ["EDITORIAL_POLL_MAX_CONCURRENCY"])
            _validate_runtime(instance_id, tick_seconds, max_concurrency)
            admission_url = os.environ.get("EDITORIAL_STORAGE_ADMISSION_ISSUER_URL", "")
            admission_token_file = os.environ.get("EDITORIAL_POLL_ADMISSION_ISSUER_TOKEN_FILE", "")
            from news_poll_admission_client import issuer_ready

            if not issuer_ready(admission_url, token_file=admission_token_file,
                                instance_id=instance_id):
                return 1
            return 0
        import psycopg
        instance_id = os.environ["EDITORIAL_INSTANCE_ID"]
        tick_seconds = int(os.environ.get("EDITORIAL_POLL_TICK_SECONDS", "30"))
        max_concurrency = int(os.environ["EDITORIAL_POLL_MAX_CONCURRENCY"])
        _validate_runtime(instance_id, tick_seconds, max_concurrency)
        control_dsn = _read_secret("EDITORIAL_CONTROL_DSN_FILE")
        news_dsn = _read_secret("EDITORIAL_NEWS_DSN_FILE")
        if args.reconcile_poll:
            result = reconcile_poll_once(
                instance_id=instance_id, source_id=args.reconcile_poll, poll_id=args.poll_id,
                control_dsn=control_dsn, news_dsn=news_dsn,
            )
            print(json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
            return {"reconciled": 0, "already_reconciled": 0,
                    "hold_unknown": 2, "conflict": 3, "finish_unknown": 4}.get(
                        result.get("status"), 5
                    )
        if args.event_digest or args.preview_observation:
            from news_store import read_event_digest
            from registry import get_current_profile

            with psycopg.connect(control_dsn) as control:
                record = get_current_profile(control, instance_id)
            if record is None:
                raise ValueError("EVENT_DIGEST_PROFILE_UNKNOWN")
            with psycopg.connect(news_dsn) as news:
                if args.event_digest:
                    result = read_event_digest(news, record)
                else:
                    from news_preview import preview_news_item
                    item, evidence = preview_news_item(news, record, args.revision, args.preview_observation)
                    result = {"state": "preview", "title": item.title, "url": item.url, "evidence": evidence,
                              "publishable": False}
            print(json.dumps(result, ensure_ascii=False))
            return 0
        source_root = Path(os.environ["EDITORIAL_SOURCE_ROOT"]).resolve(strict=True)
        if not source_root.is_dir():
            raise RuntimeError("EDITORIAL_SOURCE_ROOT_INVALID")
        raw_root = Path(os.environ.get("EDITORIAL_RAW_ASSET_ROOT", "/var/lib/news-raw"))
        raw_store = C05RawAssetAdapter(
            VolumeAssetStore(raw_root),
            principal={"subject": f"news-worker:{instance_id}",
                       "write_scopes": ["source"], "read_scopes": ["source"]},
        )
        def control_connect():
            return psycopg.connect(control_dsn)

        def news_connect():
            return psycopg.connect(news_dsn)

        admission_url = os.environ.get("EDITORIAL_STORAGE_ADMISSION_ISSUER_URL")
        if not admission_url:
            raise RuntimeError("POLL_ADMISSION_ISSUER_URL_MISSING")
        admission_token_file = os.environ.get("EDITORIAL_POLL_ADMISSION_ISSUER_TOKEN_FILE")
        if not admission_token_file:
            raise RuntimeError("POLL_ADMISSION_ISSUER_TOKEN_FILE_MISSING")

        def poll_admission_request(**kwargs):
            from news_poll_admission_client import request_admission_assertion

            return request_admission_assertion(
                admission_url, token_file=admission_token_file,
                instance_id=instance_id, **kwargs,
            )

        while True:
            cycle_failed = False
            try:
                outcomes = run_cycle(
                    instance_id=instance_id,
                    control_connect=control_connect,
                    news_connect=news_connect,
                    http_factory=_source_http,
                    raw_store=raw_store,
                    source_root=source_root,
                    poll_admission_request=poll_admission_request,
                    launch_max_concurrency=max_concurrency,
                )
                for outcome in outcomes:
                    print(json.dumps(outcome, sort_keys=True, separators=(",", ":")), flush=True)
            except Exception as exc:
                cycle_failed = True
                code = getattr(exc, "code", None)
                if not isinstance(code, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", code):
                    code = "POLL_CYCLE_FAILED"
                print(json.dumps({"status": "error", "code": code}, separators=(",", ":")),
                      flush=True)
            if args.once:
                return 1 if cycle_failed else 0
            time.sleep(tick_seconds)
    except Exception:
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
