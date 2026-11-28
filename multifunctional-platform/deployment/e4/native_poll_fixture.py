"""Local TLS feed and DB checkpoints for the isolated native news worker rehearsal."""
import hashlib
import json
import ssl
import os
import re
import secrets
import sys
import uuid
from datetime import datetime, timezone
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psycopg
import news_store
import registry

SOURCE = "https://93.184.216.34/rss"
INSTANCE = os.environ.get("FIXTURE_INSTANCE", "e4-replay")
SOURCE_ID = "e4-fixture-feed"
REPLAY_INSTANCES = {"e8-news-replay", "e8-finance-replay"}
TERMS = b"Synthetic grant to produce summaries for this fixture."


class SyntheticThreadingHTTPServer(ThreadingHTTPServer):
    """Keep the synthetic accept queue above the bounded worker concurrency."""

    request_queue_size = 128


class Feed(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in {"/api", "/article"}:
            now = datetime.now(timezone.utc).isoformat()
            if self.path == "/api":
                record = {"id":"api-one", "title":"Synthetic meteor shower forecast",
                          "text":"The observatory issued its synthetic meteor forecast.",
                          "url":"https://93.184.216.34/forecast", "date":now}
                body = json.dumps({"items":[record]}).encode()
                mime = "application/json"
            else:
                self.server.article_reads += 1
                body = (f"<h1>Synthetic observatory telescope</h1><time datetime='{now}'></time>"
                        "<article>The observatory installed a synthetic telescope.</article>").encode()
                if self.server.article_reads > 1:
                    body = b"<p>The fixture changed its markup</p>"
                mime = "text/html"
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/terms":
            self.server.terms_reads += 1
            terms = TERMS
            if INSTANCE == "finance-replay" and self.server.terms_reads > 1:
                terms = b"The synthetic fixture changed its terms."
            self.send_response(200)
            self.send_header("Content-Length", str(len(terms)))
            self.end_headers()
            self.wfile.write(terms)
            return
        replay = re.fullmatch(r"/replay/(\d{2})", self.path)
        if replay and INSTANCE in REPLAY_INSTANCES:
            source = int(replay.group(1))
            date = formatdate(self.server.published_at, usegmt=True)
            items = []
            for index in range(10):
                ident = f"observatory-{source:02}-{index}"
                title = f"Observatory report {ident}"
                body_text = f"Synthetic telescope reading for {ident}."
                author = ""
                if INSTANCE == "e8-finance-replay":
                    ident = f"finance-{source:02}-{index}"
                    title = f"Synthetic regulator bulletin {ident}"
                    body_text = f"The Helsinki regulator released bulletin {ident}."
                    author = "<dc:creator>Fixture Reporter</dc:creator>"
                items.append(f"<item><guid>{ident}</guid><title>{title}</title>{author}"
                             f"<link>https://93.184.216.34/reports/{ident}</link>"
                             f"<description>{body_text}</description><pubDate>{date}</pubDate></item>")
            body = ("<rss version='2.0' xmlns:dc='http://purl.org/dc/elements/1.1/'>"
                    "<channel><title>Replay</title>" + "".join(items)
                    + "</channel></rss>").encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/rss+xml")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path != "/rss":
            self.send_error(404)
            return
        self.server.feed_requests += 1
        if self.server.feed_requests == 2:
            if self.headers.get("If-None-Match") != '"e4-v1"':
                self.send_error(412)
                return
            self.send_response(304)
            self.end_headers()
            return
        if self.server.feed_requests > 2:
            self.send_response(429)
            self.send_header("Retry-After", "190")
            self.end_headers()
            return
        byline = ""
        title, summary = "Synthetic observatory news", "The synthetic observatory opened today."
        if INSTANCE == "finance-replay":
            title, summary = "Synthetic regulator calendar", "The regulator released its meeting calendar for Helsinki."
            byline = "<dc:creator>Fixture Reporter</dc:creator>"
        date = formatdate(usegmt=True)
        body = (f"<rss version='2.0' xmlns:dc='http://purl.org/dc/elements/1.1/'><channel><title>Fixture</title><item><guid>e4-first</guid>{byline}"
                f"<title>{title}</title><link>https://93.184.216.34/first</link>"
                f"<description>{summary}</description><pubDate>{date}</pubDate>"
                "</item></channel></rss>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/rss+xml")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("ETag", '"e4-v1"')
        self.end_headers()
        self.wfile.write(body)


def serve():
    # The 100-source replay measures the worker's bounded concurrency. A
    # single-threaded fixture would serialize every HTTPS response and mask it.
    server = SyntheticThreadingHTTPServer(("93.184.216.34", 443), Feed)
    server.daemon_threads = True
    server.published_at = datetime.now(timezone.utc).timestamp()
    server.feed_requests = server.article_reads = server.terms_reads = 0
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain("/run/tls/leaf.pem", "/run/tls/leaf.key")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    server.serve_forever()


def db(name):
    return psycopg.connect(Path("/run/secrets", name).read_text().strip())


def seed(multiple=False):
    config = json.loads(Path("/run/fixture/profile.json").read_bytes())
    config.update(instance_id=INSTANCE, topics={"include":["observatory"],"exclude":[],"languages":["en"]})
    if config["profile"] == "finance":
        config["topics"].update(include=["regulator"], entities=["regulator"], places=["Helsinki"],
                                authors=["Fixture Reporter"], publisher_groups=["fixture-regulator"])
    config["freshness"]["poll_interval_seconds"] = 60
    if INSTANCE in REPLAY_INSTANCES:
        # Replay is an internal synthetic source; exercise bounded concurrency without
        # increasing request volume against public providers.
        config["freshness"]["poll_concurrency"] = 8
    config["sources"] = [{"source_id":SOURCE_ID,"kind":"rss","url":SOURCE,"enabled":False,
                          "collector":{"max_items_per_run":10,"language_hint":"en","full_text":False},
                          "rights":{"status":"verified","basis":"Synthetic fixture license for summaries",
                                    "license_url":"https://93.184.216.34/terms",
                                    "license_terms_sha256":hashlib.sha256(TERMS).hexdigest(),
                                    "evidence_hashes":[hashlib.sha256(TERMS).hexdigest()],"allowed_uses":["summary"]}}]
    if config["profile"] == "finance":
        config["sources"][0].update(publisher_group="fixture-regulator",
                                    publisher_group_evidence_hash=hashlib.sha256(TERMS).hexdigest())
    if INSTANCE in REPLAY_INSTANCES:
        base = config["sources"][0]
        config["sources"] = [
            {**base, "source_id": f"feed-{i:02}", "url": f"https://93.184.216.34/replay/{i:02}"}
            for i in range(100)
        ]
    if multiple:
        base = config["sources"][0]
        for source_id, kind, path, extraction in (
            ("e4-api", "api", "/api", {"api": {"items_path":"items", "max_pages":1,
                "fields":{"id":"id", "title":"title", "text":"text", "url":"url", "published_at":"date"}}}),
            ("e4-html", "html", "/article", {"extraction_profile":"fixture"}),
        ):
            config["sources"].append({**base, "source_id":source_id, "kind":kind,
                "url":"https://93.184.216.34"+path, "collector":{**base["collector"], **extraction}})
    with db("control") as control:
        registry.initialize(control)
        registry.apply_profile_command(control, command_id=str(uuid.uuid4()), actor="fixture-owner",
                                       config=config, expected_revision=None)
        record = registry.get_current_profile(control, INSTANCE)
        registry.set_source_polling_activation(control, command_id=str(uuid.uuid4()), actor="fixture-owner",
                                               instance_id=INSTANCE, expected_profile_revision=record["revision"],
                                               expected_activation_revision=0, state="polling",source_ids=[s["source_id"] for s in config["sources"]])
        registry.provision_instance_poll_worker_role(
            control, instance_id=INSTANCE, password=secrets.token_urlsafe(40),
        )
    with db("news") as news:
        news_store.initialize(news)


def verify(backoff=False):
    with db("news") as news:
        counts = {}
        count_queries = (
            ("source_observations", "SELECT count(*) FROM editorial_news.source_observations WHERE instance_id=%s"),
            ("source_cursors", "SELECT count(*) FROM editorial_news.source_cursors WHERE instance_id=%s"),
            ("source_poll_events", "SELECT count(*) FROM editorial_news.source_poll_events WHERE instance_id=%s"),
            ("observations", "SELECT count(*) FROM editorial_news.observations WHERE instance_id=%s"),
            ("events", "SELECT count(*) FROM editorial_news.events WHERE instance_id=%s"),
        )
        for table, statement in count_queries:
            counts[table] = news.execute(statement, (INSTANCE,)).fetchone()[0]
        expected = {table: 1 for table in counts}
        expected["source_poll_events"] = 3 if backoff else 1
        expected["source_observations"] = 4 if backoff else 2
        assert counts == expected, counts
        if backoff:
            state = news.execute("SELECT state FROM editorial_news.source_poll_state WHERE instance_id=%s",
                                 (INSTANCE,)).fetchone()[0]
            assert state["consecutive_failures"] == 1
            assert state["next_poll_at"] - state["last_attempt_at"] >= 190

        assert news.execute("SELECT outcome FROM editorial_news.source_poll_events ORDER BY state_revision").fetchone() == ("success",)
    raw = Path("/var/lib/news-raw")
    assert any(p.is_file() and b"Synthetic observatory news" in p.read_bytes() for p in raw.rglob("*"))
    print(json.dumps(counts,sort_keys=True))


def verify_multiple():
    with db("news") as news:
        states = dict(news.execute("SELECT source_id, state->>'last_outcome' "
                                   "FROM editorial_news.source_poll_state WHERE instance_id=%s", (INSTANCE,)))
        assert states == {SOURCE_ID:"not_modified", "e4-api":"success", "e4-html":"failure"}, states
        rows = dict(news.execute("SELECT source_id,cursor_revision FROM editorial_news.source_cursors "
                                 "WHERE instance_id=%s", (INSTANCE,)))
        assert rows == {SOURCE_ID:1, "e4-api":2, "e4-html":1}, rows
        assert news.execute("SELECT count(DISTINCT source_id) FROM editorial_news.observations "
                            "WHERE instance_id=%s", (INSTANCE,)).fetchone()[0] == 3
    raw = Path("/var/lib/news-raw")
    assert any(p.is_file() and b"The fixture changed its markup" in p.read_bytes() for p in raw.rglob("*"))
    print("E4_THREE_SOURCES_OK html_failure_preserved_cursor=1 conditional_rss_revision=1 api_revision=2")


def verify_finance():
    with db("news") as news:
        rows = news.execute(
            "SELECT title, gate_accepted, gate_requested_use, decision FROM editorial_news.observations "
            "WHERE instance_id=%s", (INSTANCE,),
        ).fetchall()
        assert rows == [("Synthetic regulator calendar", True, "summary", "new_event")], rows
    raw = Path("/var/lib/news-raw")
    assert any(p.is_file() and b"The regulator released" in p.read_bytes() for p in raw.rglob("*"))
    print("E6_FINANCE_SOURCE_OK accepted_summary=1 events=1")


def verify_replay():
    with db("news") as news:
        sources, received, distinct_items, accepted, timely, p95 = news.execute(
            """SELECT count(DISTINCT source_id), count(*), count(DISTINCT canonical_url),
                      count(*) FILTER (WHERE gate_accepted AND gate_requested_use='summary'),
                      count(*) FILTER (WHERE extract(epoch FROM received_at) - published_at BETWEEN 0 AND 120),
                      percentile_disc(0.95) WITHIN GROUP
                        (ORDER BY extract(epoch FROM received_at) - published_at)
               FROM editorial_news.observations WHERE instance_id=%s""", (INSTANCE,),
        ).fetchone()
        cursors = news.execute("SELECT count(*) FROM editorial_news.source_cursors WHERE instance_id=%s",
                               (INSTANCE,)).fetchone()[0]
    print(json.dumps(dict(instance=INSTANCE, sources=sources, cursors=cursors, expected_items=1000,
                          received=received, distinct_items=distinct_items, accepted_summaries=accepted, within_two_polls=timely,
                          detection_p95_seconds=p95), sort_keys=True), flush=True)
    if (sources, cursors, received, distinct_items, accepted) != (100, 100, 1000, 1000, 1000) or timely < 950:
        raise ValueError("REPLAY_ACCEPTANCE_FAILED")


if __name__ == "__main__":
    {"verify_replay":verify_replay, "verify_finance":verify_finance, "serve":serve, "seed":seed, "seed_multiple":lambda:seed(True), "verify_multiple":verify_multiple, "verify":verify, "backoff":lambda:verify(True)}[sys.argv[1]]()
