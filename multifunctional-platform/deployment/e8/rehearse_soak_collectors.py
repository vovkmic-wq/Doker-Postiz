"""Run a simultaneous, local 0.15.28 ingestion rehearsal across four actual DB pairs."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from secrets import token_hex
import sys
import time
from uuid import uuid4

from soak_feed import PROFILES, SOURCE_ORIGIN, SOURCES, TERMS, render_feed


def poll_one(profile, pair, epoch, sources, run, raw_root, news_russian=False,
             russian_worker_fixture=False):
    import httpx
    import psycopg
    from psycopg.conninfo import make_conninfo
    from max_postiz_agent.network import SafeHTTP

    platform = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(platform / "profiles"))
    from artifact_raw_adapter import C05RawAssetAdapter
    from artifact_store import VolumeAssetStore
    from news_poll_runner import _pinned_runtime, run_cycle
    from registry import provision_instance_poll_worker_role
    from soak_ingestion import read_hour
    from soak_seed import register

    _pinned_runtime()
    instance = f"e8-{profile}-{run}"
    if news_russian and profile != "news":
        raise ValueError("SOAK_RU_NEWS_PROFILE_REQUIRED")
    control = Path(pair["control_dsn_file"]).read_text().strip()
    events = Path(pair["events_dsn_file"]).read_text().strip()
    with psycopg.connect(control) as c, psycopg.connect(events) as e:
        register(c, e, template_dir=platform / "profiles/examples", instance=instance,
                 profile=profile, source_count=sources, news_russian=news_russian)
        password = token_hex(32)
        role = provision_instance_poll_worker_role(c, instance_id=instance, password=password)
    poll_control = make_conninfo(control, user=role, password=password)
    routes = {f"{SOURCE_ORIGIN}/{profile}/replay/{n:02}": n for n in range(sources)}

    def response(request):
        if str(request.url) == SOURCE_ORIGIN + "/terms":
            payload = TERMS
        else:
            payload = render_feed(profile, routes[str(request.url)], epoch, 0,
                                  language="ru" if news_russian else "en",
                                  russian_worker_fixture=russian_worker_fixture)
        return httpx.Response(200, content=payload, request=request,
                              headers={"ETag": '"' + sha256(payload).hexdigest() + '"'})

    def http():
        return SafeHTTP(transport=httpx.MockTransport(response),
                        resolver=lambda host, port, **unused: [(None, None, None, None, ("93.184.216.34", port))])

    with_state = C05RawAssetAdapter(VolumeAssetStore(raw_root / instance),
                                    principal={"subject": instance, "read_scopes": ["source"],
                                               "write_scopes": ["source"]})
    result = run_cycle(instance_id=instance, control_connect=lambda: psycopg.connect(poll_control),
                       news_connect=lambda: psycopg.connect(events), http_factory=http, raw_store=with_state,
                       source_root=raw_root, launch_max_concurrency=1)
    with psycopg.connect(events) as e:
        receipt = read_hour(e, instance, profile, epoch, 0, 60, news_russian=news_russian,
                            russian_worker_fixture=russian_worker_fixture)
    return {"instance": instance, "successful_polls": sum(r["status"] == "success" for r in result),
            "ingestion": receipt}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-map", required=True, type=Path)
    parser.add_argument("--raw-root", required=True, type=Path)
    parser.add_argument("--sources", type=int, choices=(1, SOURCES), default=SOURCES)
    parser.add_argument("--news-russian", action="store_true",
                        help="Poll NEWS with RU-only/no-translation synthetic configuration")
    args = parser.parse_args()
    pairs = json.loads(args.database_map.read_bytes())
    if set(pairs) != set(PROFILES):
        parser.error("one DB pair for each of the four profiles is required")
    from psycopg.conninfo import conninfo_to_dict
    identities = set()
    for pair in pairs.values():
        for role in ("control_dsn_file", "events_dsn_file"):
            dsn = conninfo_to_dict(Path(pair[role]).read_text().strip())
            identity = (dsn.get("host"), dsn.get("port", "5432"), dsn.get("dbname", ""))
            if identity[0] not in ("localhost", "127.0.0.1", "::1") or not identity[2].endswith(("_test", "_fixture")):
                parser.error("local disposable fixture databases are required")
            identities.add(identity)
    if len(identities) != 8:
        parser.error("the fixture requires eight separate databases")
    epoch = int(time.time())
    run = uuid4().hex[:8]
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(poll_one, name, pairs[name], epoch, args.sources, run, args.raw_root,
                            args.news_russian and name == "news")
                for name in PROFILES]
        receipts = [j.result() for j in jobs]
    print(json.dumps({"transport": "synthetic_http", "source_epoch": epoch, "profiles": receipts}, sort_keys=True))
    def accepted(receipt):
        is_russian_news = args.news_russian and receipt["profile"] == "news"
        expected = args.sources * 10 - 1 if is_russian_news else args.sources * 10
        mirror_accounted = (not is_russian_news or
                            (receipt["ingestion"]["duplicate_rows"] == 1
                             and receipt["ingestion"]["unexpected_rows"] == 0))
        return (receipt["successful_polls"] == args.sources
                and receipt["ingestion"]["detected_items"] == expected and mirror_accounted
                and (args.sources < SOURCES or receipt["ingestion"]["meets_ingestion_target"]))

    return 0 if all(accepted(receipt) for receipt in receipts) else 1


if __name__ == "__main__":
    sys.exit(main())
