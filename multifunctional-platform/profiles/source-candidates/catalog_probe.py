"""Read-only RSS evidence for the imported NEWS RU candidate registry."""
from __future__ import annotations

import argparse
import calendar
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

import feedparser

from max_postiz_agent.config import AgentError
from max_postiz_agent.network import SafeHTTP, validate_url

CATALOG_SHA256 = "b896f1e1b3282bdf5cdd1cfb501999597e3fdae36854d26bcefa8bdbe566e29a"


def read_rss_endpoints(path: Path) -> list[tuple[int, str]]:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CATALOG_SHA256:
        raise ValueError("CATALOG_PIN_INVALID")
    document = json.loads(raw)
    return [
        (row["original_row_id"], endpoint["url"])
        for row in document["candidates"]
        for endpoint in row["endpoints"]
        if endpoint["type"] == "rss_atom_candidate"
    ]


def _article_link(feed_url: str, link: str) -> str:
    """Only the catalog probe may discard an anchor repeating the exact post ID."""
    if feed_url == "https://spb-projects.ru/forum/feed.php" and re.fullmatch(
        r"https://spb-projects\.ru/forum/viewtopic\.php\?t=[1-9][0-9]{0,18}&p=([1-9][0-9]{0,18})#p\1",
        link,
    ):
        return link.partition("#")[0]
    return link


def inspect_body(raw: bytes, url: str, now: int) -> dict:
    feed = feedparser.parse(raw)
    if feed.bozo or not feed.get("version") or not feed.entries:
        return {"result": "rss_invalid_or_empty"}
    origin = urlsplit(url).netloc.casefold()
    unique_links = set()
    fresh_links = set()
    dated_items = 0
    same_origin_items = 0
    latest = None
    for entry in feed.entries:
        time = entry.get("published_parsed") or entry.get("updated_parsed")
        if time:
            stamp = calendar.timegm(time)
            dated_items += 1
            if stamp <= now:
                latest = stamp if latest is None else max(latest, stamp)
        link = _article_link(url, entry.get("link", ""))
        try:
            if urlsplit(link).netloc.casefold() != origin:
                continue
            validate_url(link, resolve=False)
        except (AgentError, ValueError):
            continue
        if urlsplit(link).scheme != "https":
            continue
        same_origin_items += 1
        if time and now - 7_200 <= stamp <= now:
            fresh_links.add(link)
        unique_links.add(link)
    return {
        "result": "rss_parsed",
        "items": len(feed.entries),
        "dated_items": dated_items,
        "same_https_origin_items": same_origin_items,
        "unique_same_origin_links": len(unique_links),
        "fresh_same_origin_links_2h": len(fresh_links),
        "latest_nonfuture_utc": datetime.fromtimestamp(latest, timezone.utc).isoformat() if latest else None,
    }


def probe(endpoint: tuple[int, str], now: int, client_factory=SafeHTTP) -> dict:
    row, url = endpoint
    result = {"catalog_id": row, "url": url, "admitted": False}
    if urlsplit(url).scheme != "https":
        return {**result, "result": "https_required"}
    client = client_factory(max_bytes=2 * 1024 * 1024, redirects=0)
    try:
        status, content, _, final = client.get(url)
        if status != 200 or final != url:
            return {**result, "result": "exact_endpoint_required", "status": status}
        return {
            **result,
            "body_sha256": hashlib.sha256(content).hexdigest(),
            **inspect_body(content, url, now),
        }
    except AgentError as error:
        return {**result, "result": "fetch_failed", "reason_code": error.code}
    finally:
        client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--id", type=int, action="append", default=[])
    args = parser.parse_args()
    selected = read_rss_endpoints(args.catalog)
    if args.id:
        selected = [(row, url) for row, url in selected if row in args.id]
    if not selected:
        parser.error("no RSS endpoints selected")
    now = datetime.now(timezone.utc)
    with args.output.open("x", encoding="utf-8") as output:
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(lambda row: probe(row, int(now.timestamp())), selected))
        json.dump({"observed_at": now.isoformat(), "catalog_sha256": CATALOG_SHA256,
                   "scope": "workstation_https_xml_and_freshness_only",
                   "rights_verified": False, "admission_performed": False, "rows": result}, output,
                  ensure_ascii=False, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
