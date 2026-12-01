"""Serve deterministic hourly RSS inputs for the four isolated E8 consumers."""

import argparse
from datetime import datetime, timezone
from email.utils import formatdate
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import ssl
import time
from xml.etree import ElementTree as ET

PROFILES = ("news", "recipes", "finance", "trend-media")
TOPIC_KEYWORDS = {"news": "observatory", "finance": "regulator", "recipes": "recipe", "trend-media": "topic"}
RU_NEWS_TOPIC = "обсерватория"
HOURS = 72
SOURCES = 100
PER_SOURCE = 10
RU_REJECTION_CASES = {
    1: "NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED",
    2: "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN",
    3: "NEWS_RU_MATERIAL_TOO_SHORT",
}
RU_MIRROR_CASE = {"source_index": 1, "item_index": 0,
                  "reason_code": "SAME_CANONICAL_URL_ALREADY_SEEN"}
RU_WORKER_STORY = (
    "Обсерватория открыла каталог снимков Сатурна",
    "Первого декабря обсерватория открыла на своём сайте каталог снимков Сатурна, "
    "сообщила её пресс-служба. В каталог вошли только снимки с учебного телескопа. "
    "В карточках указаны время наблюдения и имя фотографа.",
)
RU_SOAK_OBJECTS = (
    "Меркурия", "Венеры", "Луны", "Марса", "Юпитера", "Сатурна", "Урана", "Нептуна", "Плутона",
)
RU_SOAK_PRODUCTS = (
    "архив фотографий", "карту видимости", "журнал наблюдений", "таблицу яркости",
    "сводку измерений", "каталог спектров", "график движения", "отчёт о наблюдениях",
)
SOURCE_ORIGIN = "https://93.184.216.34"
TERMS = b"Synthetic E8 fixture. Collection, editorial adaptation, translation and summaries permitted."
TERMS_SHA256 = sha256(TERMS).hexdigest()
DC = "http://purl.org/dc/elements/1.1/"
ET.register_namespace("dc", DC)


def hour_at(start, now):
    return int((now - start) // 3600)


def identity(profile, hour, source, item):
    return f"soak-{profile}-{hour:02}-{source:02}-{item}"


def item_fields(profile, ident, source, item, *, language="en"):
    if profile == "news":
        if language == "ru":
            if source in {0, 1} and item == 0:
                hour = int(ident.split("-")[2])
                return (f"Обсерватория вновь открыла телескоп после ремонта зеркала: выпуск {hour}",
                        "Обсерватория вновь открыла публичный телескоп после того, как техники заменили "
                        "повреждённую опору зеркала. Во время испытания перед открытием телескоп удерживал "
                        "звезду в поле зрения 40 минут. Посетители снова могут пользоваться прибором "
                        f"во время вечерних сеансов. Выпуск {hour} — вымышленное сообщение для редакционной проверки.")
            if source == 1 and item == 1:
                return ("English-only synthetic news report",
                        "An English-only synthetic report with enough words to prove the Russian intake gate "
                        "rejects a foreign-language item before it reaches the preparation queue.")
            if source == 1 and item == 2:
                return ("Смешанная новость для проверки языка",
                        "Российские специалисты подробно изучают эту новость. Российская комиссия "
                        "проверяет данные в открытом отчёте. The station also reports several additional "
                        "details in English for a mixed-language rejection fixture.")
            if source == 1 and item == 3:
                return ("Короткое сообщение обсерватории сегодня",
                        "Короткий текст.")
            return f"Сообщение об обсерватории {ident}", f"Обсерватория {source} сообщила о синтетическом событии {ident}."
        if ident == identity("news", 0, 1, 0):
            return ("Observatory reopens its public telescope after mirror repairs",
                    "The observatory reopened its public telescope after technicians replaced "
                    "a damaged mirror support. During a test before reopening, the telescope held a star "
                    "in view for 40 minutes. Visitors can again use the instrument during evening sessions. "
                    "This bulletin describes a fictional observatory for the editorial test.")
        return f"Observatory report {ident}", f"Observatory {source} measured synthetic telescope event {ident}."
    if profile == "recipes":
        return (f"Soup recipe {ident}", f"Recipe {ident}, two portions. Ingredients: "
                f"{200 + source} g carrots, {300 + item} ml water. Dice carrots, add water and simmer for 20 minutes.")
    if profile == "finance":
        if source == 0 and item == 0:
            hour = int(ident.split("-")[2])
            desk = ("payments", "settlements", "deposits", "clearing", "statistics", "reserves",
                    "liquidity", "reporting")[hour % 8]
            series = ("directory", "register", "catalogue", "ledger", "inventory", "index",
                      "handbook", "survey", "yearbook")[hour // 8]
            return (f"Regulator releases {desk} {series} archive entry {hour}",
                    f"The regulator published the historical {desk} {series} entry {hour} for public "
                    "reference. The archive records when the observation was made and identifies its source. "
                    "This fictional release contains no current market price or forecast.")
        if source in (0, 1) and item == 2:
            hour = int(ident.split("-")[2])
            return (f"Regulator margin report for settlement cycle {hour}",
                    f"The regulator described settlement cycle {hour}. The two fictional publishers "
                    f"reported the same reserve indicator at {100 + source} units.")
        return (f"Helsinki regulator bulletin {ident}",
                f"The Helsinki regulator reported a synthetic index level of {100 + source}.{item} in bulletin {ident}.")
    return (f"Synthetic trend topic {ident}", f"Publisher {source} reported synthetic topic {ident}; "
            f"this fixture entry is an input to collection, not a trend score.")


def render_feed(profile, source, start, hour, *, language="en", russian_worker_fixture=False):
    if profile not in PROFILES or not 0 <= source < SOURCES:
        raise ValueError("SOAK_SOURCE_INVALID")
    if language not in {"en", "ru"} or (language == "ru" and profile != "news"):
        raise ValueError("SOAK_LANGUAGE_INVALID")
    channel = ET.Element("channel")
    ET.SubElement(channel, "title").text = f"Synthetic {profile} feed {source:02}"
    if 0 <= hour < HOURS:
        if russian_worker_fixture and (profile != "news" or language != "ru" or source not in {0, 1}):
            raise ValueError("SOAK_RUSSIAN_WORKER_FEED_SCOPE_INVALID")
        items = range(PER_SOURCE)
        if russian_worker_fixture:
            items = (0,) if source == 0 else (0, *RU_REJECTION_CASES.keys())
        for item in items:
            ident = identity(profile, hour, source, item)
            if russian_worker_fixture and item == 0:
                # Synthetic status is carried by the fixture and its source
                # terms. The article itself contains only attributable facts.
                if hour == 0:
                    title, body = RU_WORKER_STORY
                else:
                    subject = RU_SOAK_OBJECTS[hour % len(RU_SOAK_OBJECTS)]
                    product = RU_SOAK_PRODUCTS[hour // len(RU_SOAK_OBJECTS)]
                    title = f"Обсерватория опубликовала {product} {subject}"
                    body = (
                        f"Обсерватория разместила на своём сайте {product} {subject}, "
                        "сообщила её пресс-служба. Для публикации использованы только данные "
                        "с учебного телескопа. В приложении перечислены даты наблюдений."
                    )
            else:
                title, body = item_fields(profile, ident, source, item, language=language)
            published = start + hour * 3600
            url_ident = ident
            if profile == "news" and language == "ru" and source == 1 and item == 0:
                # feed-00 is the primary in sorted profile order; feed-01 is its older mirror.
                published -= 60
                url_ident = identity("news", hour, 0, 0)
            node = ET.SubElement(channel, "item")
            fields = {"guid": ident, "title": title, "description": body,
                      "pubDate": formatdate(published, usegmt=True),
                      "link": f"{SOURCE_ORIGIN}/materials/{url_ident}", f"{{{DC}}}creator": "Fixture Reporter"}
            for key, value in fields.items():
                ET.SubElement(node, key).text = value
    doc = ET.Element("rss", version="2.0")
    doc.append(channel)
    return ET.tostring(doc, encoding="utf-8", xml_declaration=True)


class FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        route = re.fullmatch(r"/(news|recipes|finance|trend-media)/replay/([0-9]{2})", self.path)
        if route:
            russian = self.server.news_russian
            if russian and (route[1] != "news" or int(route[2]) not in {0, 1}):
                self.send_error(404)
                return
            hour = hour_at(self.server.start_epoch, time.time())
            payload = render_feed(route[1], int(route[2]), self.server.start_epoch, hour,
                                  language="ru" if russian else "en", russian_worker_fixture=russian)
            mime = "application/rss+xml"
        elif self.path == "/terms":
            payload, mime = TERMS, "text/plain"
        else:
            self.send_error(404)
            return
        etag = '"' + sha256(payload).hexdigest() + '"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("ETag", etag)
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", required=True, help="Fixed UTC time of the first batch")
    parser.add_argument("--cert", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--port", type=int, default=443)
    parser.add_argument("--news-russian", action="store_true", help="Serve only the two NEWS RU fixture sources")
    args = parser.parse_args()
    start = datetime.fromisoformat(args.start.replace("Z", "+00:00"))
    if start.utcoffset() != timezone.utc.utcoffset(start) or start.microsecond:
        parser.error("--start must be an explicit UTC time with whole seconds")
    server = ThreadingHTTPServer(("93.184.216.34", args.port), FixtureHandler)
    server.start_epoch = int(start.timestamp())
    server.news_russian = args.news_russian
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(args.cert, args.key)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    with server:
        server.serve_forever()


if __name__ == "__main__":
    main()
