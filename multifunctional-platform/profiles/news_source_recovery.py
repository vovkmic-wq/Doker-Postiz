"""Проверка припаркованных источников и восстановление HTML по снимку C05."""

from datetime import datetime
import hashlib
import json

PARK_SECONDS = 6 * 3600
PARK_FAILURES = 3
IMMEDIATE = frozenset({
    "SOURCE_HTTP_401", "SOURCE_HTTP_403", "SOURCE_AUTH_REQUIRED", "SOURCE_CAPTCHA",
    "SOURCE_CAPTCHA_REQUIRED", "SOURCE_CHALLENGE_UNRESOLVED", "SOURCE_PAYWALL_SUSPECTED",
    "SOURCE_403_UNCLASSIFIED",
})
RULES = ("[itemprop=articleBody]", ".article-body", ".article__body", ".article__text",
         ".entry-content", ".post-content", ".news-detail__text")


def parked(state):
    return (state.get("last_outcome") == "failure"
            and (state.get("last_error_code") in IMMEDIATE
                 or state.get("backoff_seconds", 0) >= PARK_SECONDS
                 or state.get("consecutive_failures", 0) >= PARK_FAILURES))


def schedule_recheck(state, previous):
    """Проверка выполняется штатным опросом, без изменения активации."""
    if parked(state) or parked(previous):
        delay = max(PARK_SECONDS, state["backoff_seconds"])
        return {**state, "backoff_seconds": delay,
                "next_poll_at": state["last_attempt_at"] + delay}
    return state


def page_gate(payload: bytes) -> None:
    """Adapted from OKIDOKIPJS/max-postiz-editorial news_intake/http_access.py
    page_gate at ee9853d3466c0cbdb3b7bba4b49b4b8c44087792, without site exemptions.
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(payload, "html.parser")
    title = soup.title.get_text(" ", strip=True).lower() if soup.title else ""
    if (title.startswith("captcha") or title.startswith("just a moment")
            or soup.select_one(".cf-turnstile, [data-sitekey], iframe[src*='turnstile']")):
        raise ValueError("SOURCE_CAPTCHA_REQUIRED")
    auth_controls = soup.select('input[type="password"],form[action*="/login"],form[action*="/signin"]')
    if auth_controls:
        raise ValueError('SOURCE_AUTH_REQUIRED')
    if (soup.select_one('iframe[src*="recaptcha"],iframe[src*="hcaptcha"],'
                         '.g-recaptcha,.h-captcha,input[name="cf-turnstile-response"]')
            or soup.select_one('script[src*="recaptcha/api"],script[src*="hcaptcha.com/1/api"]')):
        raise ValueError('SOURCE_CAPTCHA_REQUIRED')
    if soup.select_one('[data-testid="paywall"],#paywall,.paywall,.subscription-wall'):
        raise ValueError('SOURCE_PAYWALL_SUSPECTED')
    for node in soup.select('script[type="application/ld+json"]'):
        try:
            value = json.loads(node.string or node.get_text())
        except (TypeError, ValueError):
            continue
        def paid(obj):
            if isinstance(obj, dict):
                return obj.get('isAccessibleForFree') in (False, 'false') or any(paid(v) for v in obj.values())
            return isinstance(obj, list) and any(paid(v) for v in obj)
        if paid(value):
            raise ValueError('SOURCE_PAYWALL_SUSPECTED')
    if soup.select_one('js-challenge-loader,#challenge-running,#challenge-form,script[src*="/cdn-cgi/challenge-platform/"]'):
        raise ValueError('SOURCE_CHALLENGE_UNRESOLVED')
    if title == "request rejected":
        raise ValueError("SOURCE_CHALLENGE_UNRESOLVED")


def recover_article(source, capture):
    """Выбрать единственный проверяемый CSS-блок. Никаких новых запросов."""
    from bs4 import BeautifulSoup
    from max_postiz_agent.collectors import Item, clean_html, validate_item_source_url

    url = source["endpoint"]
    if (source["type"] != "html" or source["extraction_profile"] == "server_science"
            or not capture or capture["status"] != 200
            or capture["requested_url"] != url or capture["final_url"] != url):
        raise ValueError("HTML_RECOVERY_SCOPE_INVALID")
    raw = capture["content"]
    if len(raw) > 1024 * 1024 or hashlib.sha256(raw).hexdigest() != capture["receipt"]["sha256"]:
        raise ValueError("HTML_RECOVERY_CAPTURE_INVALID")
    page_gate(raw)
    soup = BeautifulSoup(raw, "html.parser")
    articles = soup.select("article")
    headings = soup.select("article h1")
    titles = soup.select('meta[property="og:title"][content]')
    dates = soup.select("article time[datetime]")
    if any(len(group) != 1 for group in (articles, headings, titles, dates)):
        raise ValueError("HTML_RECOVERY_AMBIGUOUS")
    title = clean_html(str(headings[0]))
    if not title or title != " ".join(titles[0]["content"].split()):
        raise ValueError("HTML_RECOVERY_TITLE_MISMATCH")
    try:
        date = datetime.fromisoformat(dates[0]["datetime"].replace("Z", "+00:00"))
        if date.utcoffset() is None:
            raise ValueError
        published = date.timestamp()
    except (ValueError, OverflowError, OSError):
        raise ValueError("HTML_RECOVERY_DATE_INVALID") from None
    matches = {}
    for index, selector in enumerate(RULES):
        for node in articles[0].select(selector):
            matches.setdefault(id(node), (index, node))
    if len(matches) != 1:
        raise ValueError("HTML_RECOVERY_BODY_AMBIGUOUS")
    index, body = next(iter(matches.values()))
    if body.select_one("form,nav,aside,footer,header,h1,iframe,script,style,[hidden],.advertisement"):
        raise ValueError("HTML_RECOVERY_BODY_UNSAFE")
    text = clean_html(str(body))
    if not 80 <= len(text) <= 20000 or not body.select_one("p"):
        raise ValueError("HTML_RECOVERY_BODY_INVALID")
    link = validate_item_source_url(source, url)
    capture["css_rule"] = f"css-v1-{index}"
    return Item(url, title, text, link, published, "auto",
                language_evidence={"source_language_hint": source["language_hint"]})
