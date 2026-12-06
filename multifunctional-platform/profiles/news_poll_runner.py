"""Long-running, poll-only NEWS process wrapper around one-shot worker calls."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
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


class _RelaySourceHTTP:
    """Keep HTTPS verification on the original hostname over a private socket."""

    def __init__(self, config: dict):
        import httpx
        from max_postiz_agent.network import SafeHTTP, validate_url

        if (not isinstance(config, dict) or set(config) != {"socket", "address", "urls"}
                or not isinstance(config["urls"], list) or not 1 <= len(config["urls"]) <= 16
                or any(not isinstance(url, str) or not url.startswith("https://")
                       or urlsplit(url).port not in (None, 443) for url in config["urls"])):
            raise ValueError("NEWS_SOURCE_RELAY_CONFIG_INVALID")
        hosts = {validate_url(url, resolve=False)[0] for url in config["urls"]}
        address = ip_address(config["address"])
        socket_path = Path(config["socket"])
        if (len(hosts) != 1 or not address.is_global or not socket_path.is_absolute()
                or socket_path.resolve(strict=True) != socket_path
                or not stat.S_ISSOCK(socket_path.stat().st_mode)):
            raise ValueError("NEWS_SOURCE_RELAY_CONFIG_INVALID")
        self.urls = frozenset(config["urls"])
        self.host = hosts.pop()

        def resolver(host, port, **_kwargs):
            if host != self.host or port != 443:
                raise OSError("NEWS_SOURCE_RELAY_DESTINATION_DENIED")
            return [(None, None, None, None, (str(address), port))]

        self.http = SafeHTTP(
            redirects=0, resolver=resolver, transport=httpx.HTTPTransport(uds=str(socket_path), trust_env=False),
        )

    def get(self, url, headers=None):
        from max_postiz_agent.config import AgentError

        if url not in self.urls:
            raise AgentError("NEWS_SOURCE_RELAY_URL_DENIED")
        return self.http.get(url, headers)

    def close(self):
        self.http.close()


class _RelaySourceRoutes:
    """Route exact HTTPS URLs to independently configured private sockets."""

    def __init__(self, path: Path):
        config = json.loads(path.read_bytes())
        routes = config.get("routes") if isinstance(config, dict) and set(config) == {"routes"} else [config]
        if not isinstance(routes, list) or not 1 <= len(routes) <= 100:
            raise ValueError("NEWS_SOURCE_RELAY_CONFIG_INVALID")
        self.relays = []
        self.by_url = {}
        try:
            for route in routes:
                relay = _RelaySourceHTTP(route)
                self.relays.append(relay)
                if self.by_url.keys() & relay.urls:
                    raise ValueError("NEWS_SOURCE_RELAY_URL_DUPLICATE")
                self.by_url.update(dict.fromkeys(relay.urls, relay))
        except Exception:
            self.close()
            raise

    def get(self, url, headers=None):
        from max_postiz_agent.config import AgentError

        relay = self.by_url.get(url)
        if relay is None:
            raise AgentError("NEWS_SOURCE_RELAY_URL_DENIED")
        return relay.get(url, headers)

    def close(self):
        for relay in self.relays:
            relay.close()


def _source_http():
    """Fetch only the exact registered feed or terms URL."""
    from max_postiz_agent.network import SafeHTTP

    config = os.environ.get("EDITORIAL_SOURCE_HTTPS_RELAY_CONFIG_FILE")
    if config is not None:
        return _RelaySourceRoutes(Path(config))
    return SafeHTTP(redirects=0)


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


def _validate_runtime(instance_id: str, tick_seconds: int) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise ValueError("EDITORIAL_INSTANCE_ID_INVALID")
    if type(tick_seconds) is not int or not 5 <= tick_seconds <= 300:
        raise ValueError("EDITORIAL_POLL_TICK_INVALID")


def run_cycle(
    *,
    instance_id: str,
    control_connect: Callable[[], Any],
    news_connect: Callable[[], Any],
    http_factory: Callable[[], Any],
    raw_store,
    source_root: Path,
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
    if type(max_workers) is not int or not 1 <= max_workers <= 16:
        raise ValueError("NEWS_POLL_CONCURRENCY_INVALID")
    from storage_admission import check_storage_admission

    # A soft-floor sample limits this cycle to one source at a time. Each source
    # still performs a fresh gate at the lease/fetch boundary in the worker.
    admission_hint = check_storage_admission(
        "new_collection", instance_id=instance_id,
        profile=profile_record.get("config", {}).get("profile"),
    )
    if admission_hint["state"] == "warning":
        max_workers = 1
    source_ids = activation.get("source_ids", [])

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
        if args.healthcheck:
            return 0
        import psycopg
        instance_id = os.environ["EDITORIAL_INSTANCE_ID"]
        tick_seconds = int(os.environ.get("EDITORIAL_POLL_TICK_SECONDS", "30"))
        _validate_runtime(instance_id, tick_seconds)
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
