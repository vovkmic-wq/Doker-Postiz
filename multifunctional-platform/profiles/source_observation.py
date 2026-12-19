"""Build and commit SourceObservation/v1 only after durable raw capture."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any, Callable, Protocol
from urllib.parse import urlsplit


TERMS_47NEWS_FORMAT = "47news-terms-html-v1"
TERMS_47NEWS_URL = "https://47news.ru/pages/14/"


TERMS_VOLHOV_FORMAT = "pro-volhov-terms-html-v1"
TERMS_VOLHOV_URL = "https://pro-volhov.ru/privacy-policy/"
TERMS_MCHS_FORMAT = "mchs-regional-cc-by-v1"
TERMS_MCHS_URLS = frozenset(
    f"https://{region}.mchs.gov.ru/deyatelnost/press-centr/novosti" for region in ("47", "78")
)


def canonical_mchs_terms(content: bytes) -> bytes:
    """Keep both regional licence notices byte-exact and exclude rotating headlines."""
    from bs4 import BeautifulSoup

    invalid = "SOURCE_LICENSE_TERMS_CHANGED"
    if not isinstance(content, bytes) or not 0 < len(content) <= 2 * 1024 * 1024:
        raise ValueError(invalid)
    try:
        html = content.decode("utf-8")
    except UnicodeError:
        raise ValueError(invalid) from None
    if "\x00" in html or "\ufffd" in html:
        raise ValueError(invalid)
    doc = BeautifulSoup(html, "html.parser")
    notices = doc.select("p.footer-copyright")
    blocks = re.findall(r'<p class="footer-copyright">.*?</p>', html, re.S)
    if doc.find("base") or len(notices) != 2 or len(blocks) != 2:
        raise ValueError(invalid)
    for node, block in zip(notices, blocks):
        anchors = node.select("a")
        if (BeautifulSoup(block, "html.parser").p != node or len(anchors) != 1
                or anchors[0].get("href") != "https://creativecommons.org/licenses/by/4.0/deed.ru"
                or len(re.findall(r"\shref\s*=", block, re.I)) != 1
                or " ".join(node.stripped_strings) != "Все материалы сайта доступны по лицензии: "
                "Creative Commons «Attribution» 4.0 Всемирная"):
            raise ValueError(invalid)
    return b"mchs-regional-cc-by-v1\0" + b"\0".join(block.encode() for block in blocks)


def canonical_volhov_terms(content: bytes) -> bytes:
    """Bind the full article and footer including attribution, excluding rotating news."""
    from bs4 import BeautifulSoup

    invalid = "SOURCE_LICENSE_TERMS_CHANGED"
    if not isinstance(content, bytes) or not 0 < len(content) <= 2 * 1024 * 1024:
        raise ValueError(invalid)
    try:
        html = content.decode("utf-8")
    except UnicodeError:
        raise ValueError(invalid) from None
    if "\x00" in html or "\ufffd" in html:
        raise ValueError(invalid)
    doc = BeautifulSoup(html, "html.parser")
    if doc.find("base") or len(doc.select("article")) != 1 or len(doc.select("footer")) != 1:
        raise ValueError(invalid)
    for selector in ("article#post-3", ".footer-bottom", "#block-17",
                     ".footer-bottom .footerbottom-widget > div#block-17.widget_block",
                     "footer.copyright"):
        if len(doc.select(selector)) != 1:
            raise ValueError(invalid)
    markers = ('<article id="post-3"', '</article>', '<div class="footer-bottom text-center">', '</footer>')
    if any(html.count(m) != 1 for m in markers):
        raise ValueError(invalid)
    a, b, c, d = (html.index(m) for m in markers)
    if not a < b < c < d:
        raise ValueError(invalid)
    article, bottom = html[a:b+len(markers[1])], html[c:d+len(markers[3])]
    fragment = BeautifulSoup(article + bottom, "html.parser")
    for selector in ("article", ".footer-bottom", "#block-17", "footer"):
        if fragment.select(selector) != doc.select(selector):
            raise ValueError(invalid)
    if "ссылка на pro-volhov.ru обязательна" not in doc.select_one("#block-17").get_text(" ", strip=True):
        raise ValueError(invalid)
    return b"pro-volhov-terms-html-v1\0" + article.encode() + b"\0" + bottom.encode()


def canonical_47news_terms(content: bytes) -> bytes:
    """Extract one known legal block, preserving its links and markup."""
    from bs4 import BeautifulSoup

    if not isinstance(content, bytes) or not 1 <= len(content) <= 2 * 1024 * 1024:
        raise ValueError("SOURCE_LICENSE_TERMS_CHANGED")
    try:
        html = content.decode("utf-8")
    except UnicodeError:
        raise ValueError("SOURCE_LICENSE_TERMS_CHANGED") from None
    if "\x00" in html or "\ufffd" in html:
        raise ValueError("SOURCE_LICENSE_TERMS_CHANGED")
    duplicate_href_marker = "data-terms-duplicate-href"

    def mark_duplicate_href(attributes, key, value):
        attributes[key] = value
        if key == "href":
            attributes[duplicate_href_marker] = ""

    soup = BeautifulSoup(html, "html.parser", on_duplicate_attribute=mark_duplicate_href)
    if soup.find("base", href=True) is not None:
        raise ValueError("SOURCE_LICENSE_TERMS_CHANGED")
    blocks = soup.select("#content .centercol .centerblock", limit=2)
    if len(blocks) != 1:
        raise ValueError("SOURCE_LICENSE_TERMS_CHANGED")
    block = blocks[0]
    children = block.find_all(recursive=False)
    if (block.has_attr(duplicate_href_marker) or block.find(attrs={duplicate_href_marker: True}) is not None
            or block.name != "div" or not {"centerblock", "p20", "m20"} <= set(block.get("class", []))
            or len(children) != 2 or children[0].name != "h2"
            or "header" not in children[0].get("class", []) or not children[0].get_text(strip=True)
            or children[1].name != "div" or not children[1].find("p", recursive=False)
            or not children[1].get_text(strip=True)):
        raise ValueError("SOURCE_LICENSE_TERMS_CHANGED")
    pinned = block.encode(encoding="utf-8", formatter="minimal")
    if len(pinned) > 128 * 1024:
        raise ValueError("SOURCE_LICENSE_TERMS_CHANGED")
    return pinned


class RawAssetStore(Protocol):
    def put(self, content: bytes, *, expected_sha256: str) -> dict[str, Any]: ...


class RawCaptureHTTP:
    """Persist each successful response before returning it to the parser."""

    MAX_CAPTURED_PAGES = 20
    MAX_CAPTURED_BYTES = 25 * 1024 * 1024

    def __init__(self, http, raw_store: RawAssetStore):
        self.http = http
        self.raw_store = raw_store
        self.receipts: list[dict[str, Any]] = []
        self.captures: list[dict[str, Any]] = []
        self.responses: list[dict[str, Any]] = []
        self.captured_bytes = 0
        self.last_capture: dict[str, Any] | None = None
        self.last_status: int | None = None

    def get(self, url: str, headers: dict[str, str] | None = None):
        self.last_capture = None
        self.last_status = None
        status, content, response_headers, final_url = self.http.get(url, headers)
        self.last_status = status
        self.responses.append({
            "requested_url": url,
            "final_url": final_url,
            "status": status,
        })
        if status == 200:
            if (len(self.captures) >= self.MAX_CAPTURED_PAGES
                    or self.captured_bytes + len(content) > self.MAX_CAPTURED_BYTES):
                raise ValueError("RAW_CAPTURE_LIMIT_EXCEEDED")
            digest = hashlib.sha256(content).hexdigest()
            receipt = self.raw_store.put(content, expected_sha256=digest)
            if (
                not isinstance(receipt, dict)
                or receipt.get("sha256") != digest
                or receipt.get("size_bytes") != len(content)
                or not receipt.get("asset_id")
            ):
                raise ValueError("RAW_STORE_RECEIPT_INVALID")
            self.receipts.append(receipt)
            self.captures.append({
                "requested_url": url,
                "final_url": final_url,
                "status": status,
                "content": content,
                "receipt": receipt,
            })
            self.captured_bytes += len(content)
            # Keep one transient response reference for adapters that extract
            # metadata omitted by the pinned parser. Raw remains durably stored
            # first, and the value is never returned in a public receipt.
            self.last_capture = self.captures[-1]
        return status, content, response_headers, final_url


def _utc_timestamp(value: str) -> str:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset().total_seconds() != 0:
        raise ValueError("OBSERVATION_TIME_MUST_BE_UTC")
    return parsed.isoformat().replace("+00:00", "Z")


def _validate_url(url: str) -> None:
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise ValueError("OBSERVATION_URL_INVALID")


def _contract_rights(rights: dict[str, Any]) -> dict[str, Any]:
    if (
        not isinstance(rights, dict)
        or rights.get("status") not in {"verified", "restricted", "unknown", "rejected"}
        or not isinstance(rights.get("basis"), str)
        or not rights["basis"].strip()
        or len(rights["basis"]) > 512
    ):
        raise ValueError("OBSERVATION_RIGHTS_INVALID")
    evidence = rights.get("evidence_hashes")
    if not isinstance(evidence, list):
        raise ValueError("OBSERVATION_RIGHTS_INVALID")
    hashes = []
    for item in evidence:
        digest = item.removeprefix("sha256:") if isinstance(item, str) else ""
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("OBSERVATION_RIGHTS_INVALID")
        hashes.append(f"sha256:{digest}")
    if len(set(hashes)) != len(hashes):
        raise ValueError("OBSERVATION_RIGHTS_INVALID")
    result = {"status": rights["status"], "basis": rights["basis"], "evidence_hashes": hashes}
    if rights.get("license_url"):
        _validate_url(rights["license_url"])
        result["license_url"] = rights["license_url"]
    return result


def build_source_observation(
    *,
    instance_id: str,
    source_id: str,
    cursor: str | None,
    url: str,
    fetched_at: str,
    raw_sha256: str,
    parser_version: str,
    rights: dict[str, Any],
    completeness: str,
    published_at: str | None = None,
    updated_at: str | None = None,
    license_terms: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Construct the platform-v1 envelope and validate its local invariants."""
    if (
        not isinstance(instance_id, str)
        or not isinstance(source_id, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", instance_id)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", source_id)
    ):
        raise ValueError("OBSERVATION_ID_INVALID")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > 2048):
        raise ValueError("OBSERVATION_CURSOR_INVALID")
    _validate_url(url)
    if len(raw_sha256) != 64 or any(char not in "0123456789abcdef" for char in raw_sha256):
        raise ValueError("OBSERVATION_RAW_HASH_INVALID")
    if not isinstance(parser_version, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}", parser_version
    ):
        raise ValueError("OBSERVATION_PARSER_VERSION_INVALID")
    contract_rights = _contract_rights(rights)
    if completeness not in {"complete", "partial", "truncated", "unknown"}:
        raise ValueError("OBSERVATION_COMPLETENESS_INVALID")
    result = {
        "contract": "SourceObservation/v1",
        "instance_id": instance_id,
        "source_id": source_id,
        "cursor": cursor,
        "url": url,
        "fetched_at": _utc_timestamp(fetched_at),
        "raw_hash": f"sha256:{raw_sha256}",
        "parser_version": parser_version,
        "rights": contract_rights,
        "completeness": completeness,
    }
    if license_terms is not None:
        if (not isinstance(license_terms, dict) or set(license_terms) != {"format", "sha256"}
                or (license_terms["format"], url) not in (
                    (TERMS_47NEWS_FORMAT, TERMS_47NEWS_URL), (TERMS_VOLHOV_FORMAT, TERMS_VOLHOV_URL),
                    *((TERMS_MCHS_FORMAT, endpoint) for endpoint in TERMS_MCHS_URLS))
                or contract_rights.get("license_url") != url or contract_rights["status"] != "verified"
                or not isinstance(license_terms["sha256"], str)
                or ("sha256:" + license_terms["sha256"]) not in contract_rights["evidence_hashes"]):
            raise ValueError("OBSERVATION_RIGHTS_INVALID")
        result["license_terms"] = license_terms.copy()
    if published_at is not None:
        result["published_at"] = _utc_timestamp(published_at)
    if updated_at is not None:
        result["updated_at"] = _utc_timestamp(updated_at)
    return result


def validate_source_observation(value: dict[str, Any]) -> None:
    """Reject envelopes that cannot be reproduced exactly by the v1 builder."""
    try:
        expected = build_source_observation(
            instance_id=value["instance_id"],
            source_id=value["source_id"],
            cursor=value["cursor"],
            url=value["url"],
            fetched_at=value["fetched_at"],
            raw_sha256=value["raw_hash"].removeprefix("sha256:"),
            parser_version=value["parser_version"],
            rights=value["rights"],
            completeness=value["completeness"],
            published_at=value.get("published_at"),
            updated_at=value.get("updated_at"),
            license_terms=value.get("license_terms"),
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValueError("SOURCE_OBSERVATION_INVALID") from None
    if expected != value:
        raise ValueError("SOURCE_OBSERVATION_INVALID")


def capture_and_commit(
    *,
    content: bytes,
    raw_store: RawAssetStore,
    observation: dict[str, Any],
    next_cursor: Any,
    expected_cursor_revision: int,
    commit_page: Callable[[dict[str, Any], dict[str, Any], str | None, int], dict[str, Any]],
) -> dict[str, Any]:
    """Persist raw bytes first; then atomically commit observation and cursor.

    ``commit_page`` must store the observation and perform cursor compare-and-swap
    in one database transaction. It receives the verified raw-store receipt and
    must return the committed cursor revision, cursor, and canonical observation
    hash. A failure before that call cannot advance the cursor.
    """
    if not isinstance(content, bytes):
        raise ValueError("RAW_CONTENT_MUST_BE_BYTES")
    if type(expected_cursor_revision) is not int or expected_cursor_revision < 0:
        raise ValueError("CURSOR_REVISION_INVALID")
    validate_source_observation(observation)
    digest = hashlib.sha256(content).hexdigest()
    if observation.get("raw_hash") != f"sha256:{digest}":
        raise ValueError("RAW_HASH_MISMATCH")
    receipt = raw_store.put(content, expected_sha256=digest)
    if (
        not isinstance(receipt, dict)
        or receipt.get("sha256") != digest
        or receipt.get("size_bytes") != len(content)
        or not receipt.get("asset_id")
    ):
        raise ValueError("RAW_STORE_RECEIPT_INVALID")
    result = commit_page(observation, receipt, next_cursor, expected_cursor_revision)
    if (
        not isinstance(result, dict)
        or result.get("cursor_revision") != expected_cursor_revision + 1
        or result.get("cursor") != next_cursor
        or result.get("observation_hash") != hashlib.sha256(_canonical(observation)).hexdigest()
    ):
        raise ValueError("SOURCE_PAGE_COMMIT_UNVERIFIED")
    return {
        "observation": observation,
        "raw_asset": receipt,
        "cursor": next_cursor,
        "cursor_revision": expected_cursor_revision + 1,
        "observation_hash": result["observation_hash"],
    }


def _canonical(value: dict[str, Any]) -> bytes:
    import json

    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
