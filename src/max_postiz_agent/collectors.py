# Сбор материалов, очистка текста и определение языка.
"""RSS, HTML and authorized messenger collectors."""

import calendar
from email.utils import parsedate_to_datetime
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import unquote, urlsplit

import feedparser
from bs4 import BeautifulSoup

from .config import AgentError
from .network import canonical_url


def rss_timestamp(entry: dict) -> int | None:
    """Parse explicit MSK as UTC+03 for modern feeds, preserving source bytes."""
    for key in ("published", "updated"):
        raw = entry.get(key) or ""
        if re.search(r"\sMSK\s*$", raw, re.IGNORECASE):
            # feedparser treats the unrecognised MSK suffix as UTC.
            try:
                stamp = re.sub(r"\sMSK\s*$", " +0300", raw, flags=re.IGNORECASE)
                value = parsedate_to_datetime(stamp)
                offset = value.utcoffset()
                if value.year < 2015 or offset is None or offset.total_seconds() != 10800:
                    return None
                return int(value.timestamp())
            except (ValueError, TypeError, OverflowError, OSError):
                return None
        parsed = entry.get(key + "_parsed")
        if parsed:
            return calendar.timegm(parsed)
    return None


# Структура Item объединяет связанные данные и операции модуля.
@dataclass
class Item:
    external_id: str
    title: str
    text: str
    url: str
    published_at: float | None = None
    language: str = "auto"
    media: list = field(default_factory=list)
    language_evidence: dict = field(default_factory=dict)


# Извлекаем текст без исполняемой разметки.
def clean_html(text):
    soup = BeautifulSoup(text, "html.parser")
    # Последовательно обрабатываем элементы: soup.select('script,style,nav,footer,header,aside').
    for node in soup.select("script,style,nav,footer,header,aside"):
        node.decompose()
    return " ".join(soup.get_text(" ").split())


# Оцениваем язык текста для редакционных ограничений.
def detect_language(text):
    text = re.sub(r"https?://\S+", "", text)
    ru = len(re.findall("[а-яА-ЯёЁ]", text))
    latin = len(re.findall("[a-zA-Z]", text))
    return "ru" if ru > latin else "en"


_RU_MARKERS = frozenset(
    {
        "астрономы", "будет", "будут", "было", "были", "вместе", "вновь", "глава",
        "городе", "городской", "который", "которая", "которые", "месяцев", "наблюдений",
        "находится", "новую", "области", "однако", "петербург", "петербурге",
        "петербурга", "планету",
        "пояснили", "после", "российские", "сообщает", "сообщили", "согласно", "сегодня",
        "также", "тысяч", "течение", "уточнили", "чтобы", "является",
    }
)
_NEWS_RU_MARKERS = _RU_MARKERS | frozenset(
    {
        "двух", "депутата", "депутатов", "избранному", "избранный", "меньше",
        "прощает", "разошлись", "старого", "следственный", "спору", "взглядах",
        "подключился", "которого", "несколько", "появилась", "появились",
        "неужели", "воскресенье", "объявил",
        "петербургские", "петербургских", "петербургского", "петербургскому",
        "петербургскими", "петербургскую", "петербургская", "петербургское",
        "сообщила",
    }
)
_NON_RU_CYRILLIC = {
    "uk": frozenset("іїєґ"),
    "be": frozenset("ўі"),
    "sr": frozenset("јљњћџ"),
    "mk": frozenset("ѓќѕ"),
    "uz_tg": frozenset("ғқҳ"),
}
# Shared by intake and profile gates so both reject the same Cyrillic scripts.
NON_RUSSIAN_CYRILLIC_CHARS = frozenset().union(*_NON_RU_CYRILLIC.values())
_BG_MARKERS = frozenset(
    {"това", "важна", "хората", "съобщиха", "съобщена", "беше", "институциите", "очакват"}
)
_NEWS_RU_BG_MARKERS = frozenset(
    {
        "това", "хората", "съобщиха", "беше", "институциите", "очакват",
        "общинският", "обсъди", "заседанието", "комисията", "жителите",
        "днес", "представиха", "планът", "строителни", "дейности", "подробен",
        "преглед", "местните",
    }
)
_NEWS_RU_RECHECK_PHRASES = (
    # Грамматические конструкции для неопределённого поля. Второе поле
    # проверяется независимо, а признаки другого языка исключают повторный допуск.
    re.compile(r"\b[а-яё]{3,}(?:ают|яют|уют|или|али|ает|яет) об [а-яё]{3,}(?:ении|ании|ости)\b"),
    re.compile(r"\bв [а-яё]{3,}(?:ском|цком) [а-яё]{3,}(?:е|ии)\b"),
    re.compile(r"\b[а-яё]{3,}(?:ал|ала|али) о [а-яё]{3,}(?:стве|ении|ании)\b"),
    re.compile(r"\bв этом [а-яё]{3,}(?:е|у)\b"),
    re.compile(r"\bк концу [а-яё]{3,}[ая]\b"),
    re.compile(r"\b[а-яё]{3,}(?:ётся|ется) (?:ао|[а-яё]{3,}оду|[а-яё]{3,}ету)\b"),
    re.compile(r"\b[а-яё]{3,}(?:ит|или|ят) перечень\b"),
    re.compile(r"\bв [а-яё]{3,} (?:добавят|включат)\b"),
    re.compile(r"\bследует из [а-яё]{3,}(?:ых|ий|ов)\b"),
    re.compile(r"\b(?:изменение [а-яё]{3,} на|от [а-яё]{3,}а [а-яё]{3,}или)\b"),
    re.compile(r"\bпри тушении\b"),
    re.compile(r"\bнашли погибшего\b"),
    re.compile(r"\bпроизошла в деревне\b"),
)
_RUSSIAN_ALPHABET = frozenset("абвгдеёжзийклмнопрстуфхцчшщъыьэюя")


def normalize_language_tag(value):
    """Return a bounded base language tag or an empty string for invalid hints."""
    if not isinstance(value, str) or len(value) > 64:
        return ""
    normalized = value.strip().replace("_", "-").lower()
    if not re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})*", normalized):
        return ""
    base = normalized.split("-", 1)[0]
    return "" if base in {"auto", "und"} else base


def detect_language_evidence(
    text,
    parser_language="auto",
    *,
    min_text_chars=30,
    min_russian_markers=2,
    min_bulgarian_markers=2,
    marker_profile="default",
):
    """Return language evidence; require Russian vocabulary, not script alone."""
    text = re.sub(r"https?://\S+", "", text if isinstance(text, str) else "")
    letters = [char for char in text if char.isalpha()]
    cyrillic = sum("\u0400" <= char <= "\u04ff" for char in letters)
    latin = sum("a" <= char.lower() <= "z" for char in letters)
    other_letters = len(letters) - cyrillic - latin
    words = set(re.findall(r"[а-яё]+", text.casefold()))
    if marker_profile == "default":
        russian_markers = _RU_MARKERS
        bulgarian_markers = _BG_MARKERS
    elif marker_profile == "news_ru":
        russian_markers = _NEWS_RU_MARKERS
        bulgarian_markers = _NEWS_RU_BG_MARKERS
    else:
        raise ValueError("unsupported language marker profile")
    markers = sorted(words & russian_markers)
    bg_markers = sorted(words & bulgarian_markers)
    text_chars = set(text.casefold())
    distinctive = sorted(
        {
            language: sorted(text_chars & chars)
            for language, chars in _NON_RU_CYRILLIC.items()
            if text_chars & chars
        }.items()
    )
    parser_tag = normalize_language_tag(parser_language)
    total = len(letters)
    share = cyrillic / total if total else 0.0
    # Russian-specific vocabulary is required; a Cyrillic/Latin ratio cannot
    # distinguish Russian from Ukrainian, Bulgarian, Serbian or other scripts.
    if distinctive:
        heuristic = "non_ru_cyrillic"
    elif total >= 30 and len(bg_markers) >= min_bulgarian_markers:
        heuristic = "bg"
    elif total >= min_text_chars and share >= 0.8 and len(markers) >= min_russian_markers:
        heuristic = "ru"
    elif total >= 30 and latin / total >= 0.8:
        heuristic = "en"
    else:
        heuristic = "und"
    if parser_tag and len(parser_tag) in {2, 3} and parser_tag not in {"ru", "en"}:
        language = parser_tag
    elif parser_tag and heuristic in {"ru", "en"} and parser_tag != heuristic:
        language = "und"
    else:
        language = heuristic
    return {
        "language": language,
        "parser_language": parser_tag,
        "parser_language_normalized": parser_tag,
        "heuristic_language": heuristic,
        "cyrillic_chars": cyrillic,
        "latin_chars": latin,
        "other_letters": other_letters,
        "letter_count": total,
        "cyrillic_share": round(share, 4),
        "russian_markers": markers,
        "bulgarian_markers": bg_markers,
        "non_russian_cyrillic": distinctive,
    }


def recheck_news_ru_language(title, body, title_evidence, body_evidence):
    """Recheck ambiguous NEWS fields using independently attested Russian phrases."""
    evidence = (title_evidence, body_evidence)
    if "und" not in {assessment["language"] for assessment in evidence}:
        return False
    for text, assessment, minimum in zip((title, body), evidence, (6, 30), strict=True):
        if not isinstance(text, str) or assessment["language"] not in {"ru", "und"}:
            return False
        if (assessment["parser_language"] not in {"", "ru"} or assessment["bulgarian_markers"]
                or assessment["non_russian_cyrillic"] or assessment["letter_count"] < minimum):
            return False
        normalized = " ".join(unicodedata.normalize("NFKC", text).casefold().split())
        if any(char.isalpha() and char not in _RUSSIAN_ALPHABET for char in normalized):
            return False
        if assessment["language"] == "und" and not any(
            phrase.search(normalized) for phrase in _NEWS_RU_RECHECK_PHRASES
        ):
            return False
    return True


class _OutsideArticleSection(AgentError):
    """URL прошёл проверку адреса и пути, но раздел не включён в сбор."""


def validate_item_source_url(source, url):
    """Bind a collected article URL to its source's explicit origin/path allowlist."""
    policy = source.get("article_url_policy") if isinstance(source, dict) else None
    if (not isinstance(policy, dict) or set(policy) != {"origin", "path_prefixes"}
            or not isinstance(policy.get("origin"), str)
            or not isinstance(policy.get("path_prefixes"), list)
            or not policy["path_prefixes"]):
        raise AgentError("SOURCE_ARTICLE_URL_POLICY_REQUIRED", 409)
    try:
        origin = urlsplit(policy["origin"])
        if (origin.scheme != "https" or not origin.hostname or origin.username or origin.password
                or origin.port not in {None, 443} or origin.path not in {"", "/"}
                or origin.query or origin.fragment):
            raise ValueError
        allowed_origin = (
            origin.scheme.lower(), origin.hostname.rstrip(".").lower(), origin.port or 443
        )
        parsed = urlsplit(url)
        actual_origin = (
            parsed.scheme.lower(), parsed.hostname.rstrip(".").lower(), parsed.port or 443
        )
        if (parsed.username or parsed.password or parsed.fragment or actual_origin != allowed_origin
                or not parsed.path.startswith("/") or not isinstance(url, str)):
            raise ValueError
        prefixes = policy["path_prefixes"]
        if any(
            not isinstance(prefix, str)
            or not prefix.startswith("/")
            or prefix.startswith("//")
            or prefix.rstrip("/") == ""
            or "?" in prefix
            or "#" in prefix
            or "\\" in prefix
            or any(part in {".", ".."} for part in unquote(prefix).split("/"))
            for prefix in prefixes
        ):
            raise ValueError
        decoded_path = unquote(parsed.path)
        if ("\\" in decoded_path or re.search(r"%2e|%2f|%5c|%25", parsed.path, re.IGNORECASE)
                or any(part in {".", ".."} for part in decoded_path.split("/"))):
            raise ValueError
        if not any(decoded_path == prefix.rstrip("/")
                   or decoded_path.startswith(prefix.rstrip("/") + "/")
                   for prefix in prefixes):
            raise _OutsideArticleSection("SOURCE_ARTICLE_URL_OUTSIDE_POLICY", 409)
        return canonical_url(url)
    except (ValueError, TypeError, AttributeError) as exc:
        raise AgentError("SOURCE_ARTICLE_URL_OUTSIDE_POLICY", 409) from exc


# Собираем материалы разрешённого веб-источника.
def collect_web(source, cursor, http, root, *, excluded_sections=None):
    # Этот профиль обслуживает строгий серверный сборщик с доказательствами
    # лицензии и полными ссылками. Общий HTML-парсер не может заменить его.
    if source.get("extraction_profile") == "server_science":
        raise AgentError("SCIENCE_DEDICATED_COLLECTOR_REQUIRED", 409)
    if source["type"] == "json_api":
        from .json_source import collect_json
        return collect_json(source, cursor, http, root)
    headers = {}
    # Обрабатываем ветвь при условии: cursor.get('etag').
    if cursor.get("etag"):
        headers["If-None-Match"] = cursor["etag"]
    # Обрабатываем ветвь при условии: cursor.get('last_modified').
    if cursor.get("last_modified"):
        headers["If-Modified-Since"] = cursor["last_modified"]
    status, content, returned_headers, url = http.get(source["endpoint"], headers)
    # Обрабатываем ветвь при условии: status == 304.
    if status == 304:
        return [], cursor
    items = []
    # Обрабатываем ветвь при условии: source['type'] == 'rss'.
    if source["type"] == "rss":
        feed = feedparser.parse(content)
        # Обрабатываем ветвь при условии: not feed.entries and (feed.bozo or not feed.feed).
        if not feed.entries and (feed.bozo or not feed.feed):
            raise AgentError("INVALID_FEED")
        # Последовательно обрабатываем элементы: feed.entries[:source['max_items_per_run']].
        for entry in feed.entries[: source["max_items_per_run"]]:
            link = entry.get("link", "")
            # Обрабатываем ветвь при условии: not link.
            if not link:
                continue
            text = clean_html(entry.get("summary", entry.get("description", "")))
            # Обрабатываем ветвь при условии: source['full_text'] and entry.get('content').
            if source["full_text"] and entry.get("content"):
                text = clean_html(entry.content[0].get("value", text))
            published = rss_timestamp(entry)
            try:
                article_url = validate_item_source_url(source, canonical_url(link))
            except _OutsideArticleSection:
                if excluded_sections is None:
                    raise
                excluded_sections.append(len(items) + len(excluded_sections) + 1)
                continue
            parser_language = entry.get("language") or feed.feed.get("language") or "auto"
            items.append(
                Item(
                    str(entry.get("id", link)),
                    entry.get("title", ""),
                    text,
                    article_url,
                    published,
                    parser_language,
                    [
                        {"url": e.get("href", ""), "mime": e.get("type", "")}
                        for e in entry.get("enclosures", [])
                        if e.get("type", "").startswith("video/")
                    ],
                    {"source_language_hint": source.get("language_hint", "auto")},
                )
            )
        if excluded_sections and not items:
            raise AgentError("SOURCE_ARTICLE_URL_OUTSIDE_POLICY", 409)
    # Обрабатываем ветвь при условии: source['type'] == 'html'.
    elif source["type"] == "html":
        from .config import inside, parse_json

        profile_path = inside(root, f"config/extraction/{source['extraction_profile']}.json")
        # Обрабатываем ветвь при условии: not profile_path.exists().
        if not profile_path.exists():
            raise AgentError("EXTRACTION_PROFILE_MISSING")
        profile = parse_json(profile_path.read_text(encoding="utf-8-sig"))
        soup = BeautifulSoup(content, "html.parser")
        body, title = (
            soup.select_one(profile["body_selector"]),
            soup.select_one(profile["title_selector"]),
        )
        # Обрабатываем ветвь при условии: not body or not title.
        if not body or not title:
            raise AgentError("ARTICLE_SELECTOR_NO_MATCH")
        published = None
        # Обрабатываем ветвь при условии: profile.get('date_selector').
        if profile.get("date_selector"):
            node = soup.select_one(profile["date_selector"])
            # Обрабатываем ветвь при условии: node and node.get('datetime').
            if node and node.get("datetime"):
                # Выполняем операцию с отдельной обработкой возможных ошибок.
                try:
                    dt = datetime.fromisoformat(node["datetime"].replace("Z", "+00:00"))
                    # Обрабатываем ветвь при условии: dt.tzinfo is None.
                    if dt.tzinfo is None:
                        raise ValueError
                    published = dt.astimezone(UTC).timestamp()
                # Обрабатываем ValueError и выбираем допустимый исход.
                except ValueError:
                    published = None
        article_url = validate_item_source_url(source, url)
        items.append(
            Item(
                url,
                clean_html(str(title)),
                clean_html(str(body)),
                article_url,
                published,
                "auto",
                language_evidence={"source_language_hint": source.get("language_hint", "auto")},
            )
        )
    else:
        # Альтернативная ветвь после проверки основного условия.
        raise AgentError("UNSUPPORTED_SOURCE")
    return items, {
        "etag": returned_headers.get("etag"),
        "last_modified": returned_headers.get("last-modified"),
    }


# Преобразуем сообщения платформы в единый формат материалов.
def messenger_items(platform, payload, source):
    # Обрабатываем ветвь при условии: platform == 'telegram'.
    if platform == "telegram":
        message = payload.get("channel_post") or payload.get("edited_channel_post")
        # Обрабатываем ветвь при условии: not message or str(message.get('chat', {}).get('id')) != source['external_chat_id'].
        if not message or str(message.get("chat", {}).get("id")) != source["external_chat_id"]:
            return []
        text = message.get("text", message.get("caption", ""))
        mid = str(message["message_id"])
        username = message.get("chat", {}).get("username")
        link = f"https://t.me/{username}/{mid}" if username else ""
        return [
            Item(
                mid,
                text.split("\n")[0][:200],
                text,
                link,
                message.get("date"),
                detect_language(text),
            )
        ]
    message = payload.get("message", {})
    # Обрабатываем ветвь при условии: str(message.get('recipient', {}).get('chat_id')) != source['external_chat_id'].
    if str(message.get("recipient", {}).get("chat_id")) != source["external_chat_id"]:
        return []
    body = message.get("body", {})
    text = body.get("text", "")
    return [
        Item(
            str(body.get("mid", "")),
            text.split("\n")[0][:200],
            text,
            message.get("url", ""),
            message.get("timestamp", 0) / 1000 or None,
            detect_language(text),
        )
    ]
