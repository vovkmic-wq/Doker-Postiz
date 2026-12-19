"""Parse a bounded public channel preview. No transport, persistence or editorial approval."""

from datetime import datetime
import re
from bs4 import BeautifulSoup
from max_postiz_agent.collectors import Item, clean_html, detect_language
from legacy_collector_adapter import candidate_from_legacy_item


def _preview(platform, handle, raw, source_id):
    if platform not in ("telegram", "max") or not re.fullmatch("[a-zA-Z0-9_]{3,64}", handle):
        raise ValueError("PREVIEW_SCOPE_INVALID")
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 1048576:
        raise ValueError("PREVIEW_SIZE")
    soup = BeautifulSoup(raw.decode("utf-8", "strict"), "html.parser")
    tg = platform == "telegram"
    nodes = soup.select(
        ".tgme_widget_message[data-post]" if tg else ".channel-posts__item a.channel-post"
    )
    if not 0 < len(nodes) <= 100:
        raise ValueError("PREVIEW_SHAPE_INVALID")
    origin = ("https://t.me/" if tg else "https://max.ru/") + handle + "/"
    pattern = re.compile(
        re.escape(origin) + ("([1-9][0-9]{0,18})" if tg else "([A-Za-z0-9_-]{5,128})")
    )
    results = []
    failures = []
    seen = {}
    conflicts = set()
    for i, node in enumerate(nodes):
        try:
            if node.select_one(".tgme_widget_message_forwarded_from,.channel-post__forward"):
                raise ValueError("FORWARDED_REVIEW_REQUIRED")
            anchor = node.select_one("a.tgme_widget_message_date") if tg else node
            match = pattern.fullmatch(anchor.get("href", "") if anchor else "")
            if not match or (tg and node.get("data-post") != handle + "/" + match[1]):
                raise ValueError("PREVIEW_LINK_INVALID")
            link = match[0]
            dates = anchor.select("time[datetime]")
            body = node.select(".tgme_widget_message_text" if tg else ".channel-post__content")
            if len(dates) != 1 or not body:
                raise ValueError("PREVIEW_FIELD_MISSING")
            versions = {clean_html(str(t)) for t in body}
            if len(versions) != 1:
                raise ValueError("PREVIEW_TEXT_AMBIGUOUS")
            try:
                stamp = datetime.fromisoformat(dates[0]["datetime"])
            except ValueError:
                raise ValueError("PREVIEW_DATE_INVALID") from None
            if stamp.utcoffset() is None:
                raise ValueError("PREVIEW_DATE_INVALID")
            text = versions.pop()
            if tg and node.select_one(
                ".tgme_widget_message_text_more, .tgme_widget_message_text_read_more"
            ):
                raise ValueError("PREVIEW_TRUNCATED")
            if not text:
                raise ValueError("PREVIEW_EMPTY")
            identity = (text, stamp.timestamp())
            if link in seen:
                if seen[link] != identity:
                    conflicts.add(link)
                    raise ValueError("PREVIEW_REVISION_CONFLICT")
                raise ValueError("PREVIEW_DUPLICATE")
            item = Item(
                external_id=platform + ":" + handle + ":" + match[1],
                title=text[:180],
                text=text,
                url=link,
                published_at=stamp.timestamp(),
                language=detect_language(text),
            )
            results.append(candidate_from_legacy_item(source_id, item))
            seen[link] = identity
        except ValueError as exc:
            failures.append((i, str(exc)))
    return [row for row in results if row["url"] not in conflicts], failures


def _max_detail(preview_item, raw):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 1048576:
        raise ValueError("DETAIL_SIZE")
    doc = BeautifulSoup(raw.decode("utf-8", "strict"), "html.parser")
    links = doc.select("link[rel=canonical]")
    dates = doc.select("time.date[datetime]")
    if len(links) != 1 or links[0].get("href") != preview_item["url"] or len(dates) != 1:
        raise ValueError("DETAIL_IDENTITY_INVALID")
    stamp = datetime.fromisoformat(dates[0]["datetime"])
    if stamp.utcoffset() is None or stamp.timestamp() != preview_item["published_at"]:
        raise ValueError("DETAIL_STAMP_INVALID")
    parts = [
        clean_html(str(n))
        for n in doc.select("p.paragraph")
        if not n.find_parent("a", class_="channel-post")
    ]
    text = " ".join(part for part in parts if part)
    prefix = preview_item["text"].rstrip("." + chr(8230)).strip()
    if not prefix or not text.startswith(prefix) or text.endswith(("...", chr(8230))):
        raise ValueError("DETAIL_PREVIEW_MISMATCH")
    return candidate_from_legacy_item(
        preview_item["source_id"],
        Item(
            external_id=preview_item["external_id"],
            title=text[:180],
            text=text,
            url=preview_item["url"],
            published_at=stamp.timestamp(),
            language=detect_language(text),
        ),
    )


def _scope(source):
    if source.get("kind") != "html" or source.get("enabled") is not False:
        raise ValueError("PREVIEW_SCOPE_INVALID")
    match = re.fullmatch(r"https://(t\.me/s|max\.ru)/([A-Za-z0-9_]{3,64})", source.get("url", ""))
    if not match:
        raise ValueError("PREVIEW_SCOPE_INVALID")
    platform = "telegram" if match[1] == "t.me/s" else "max"
    collector = source["collector"]
    limit = collector["max_items_per_run"]
    if (
        type(limit) is not int
        or not 1 <= limit <= 100
        or collector.get("extraction_profile") != platform + "_public_v1"
    ):
        raise ValueError("PREVIEW_SCOPE_INVALID")
    policy = source.get("article_url_policy", {})
    origin = "https://t.me" if platform == "telegram" else "https://max.ru"
    if policy.get("origin") != origin or policy.get("path_prefixes") != ["/" + match[2] + "/"]:
        raise ValueError("PREVIEW_SCOPE_INVALID")
    return platform, match[2], limit


def public_channel_candidates(source, raw, *, details=None):
    """Parse already captured pages. The caller owns policy checks and raw receipts."""
    platform, handle, limit = _scope(source)
    rows, rejected = _preview(platform, handle, raw, source["source_id"])
    if platform == "telegram":
        return rows[:limit], rejected
    output = []
    for row in rows[:limit]:
        body = (details or {}).get(row["url"])
        if body is None:
            rejected.append((row["external_id"], "DETAIL_REQUIRED"))
            continue
        try:
            output.append(_max_detail(row, body))
        except (ValueError, OverflowError) as exc:
            code = str(exc)
            rejected.append(
                (
                    row["external_id"],
                    code if code.startswith(("DETAIL_", "LEGACY_")) else "DETAIL_INVALID",
                )
            )
    return output, rejected


def collect_public_channel(source, capture):
    """Use only the worker's approved HTTP route and receipt-backed captures."""
    from collections import Counter

    platform, handle, limit = _scope(source)
    rights = source["rights"]
    if rights["status"] != "verified" or "summary" not in rights["allowed_uses"]:
        raise ValueError("CHANNEL_SUMMARY_NOT_ALLOWED")

    def read(url):
        status, content, _, final = capture.get(url)
        if final != url or status != 200:
            raise ValueError("CHANNEL_RESPONSE_INVALID")
        return content

    raw = read(source["url"])
    details = {}
    if platform == "max":
        rows, _ = _preview(platform, handle, raw, source["source_id"])
        targets = rows[:limit]
        if len(targets) + len(capture.captures) > capture.MAX_CAPTURED_PAGES:
            raise ValueError("RAW_CAPTURE_LIMIT_EXCEEDED")
        for row in targets:
            details[row["url"]] = read(row["url"])
    candidates, errors = public_channel_candidates(source, raw, details=details)
    if not candidates:
        raise ValueError(errors[0][1] if errors else "CHANNEL_NO_USABLE_POSTS")
    items = [
        Item(
            row["external_id"],
            row["title"],
            row["text"],
            row["url"],
            row["published_at"],
            row["language"],
        )
        for row in candidates
    ]
    # No high-water mark: pinned posts and edits may reorder the page.
    counts = Counter(code for _, code in errors)
    return items, {"channel_rejections": dict(counts)}
