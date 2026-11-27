"""Local TLS feed and DB checkpoints for the isolated native news worker rehearsal."""
import hashlib
import json
import ssl
import sys
import uuid
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import psycopg
import news_store
import registry

SOURCE = "https://93.184.216.34/rss"
INSTANCE = "e4-replay"
SOURCE_ID = "e4-fixture-feed"
TERMS = b"Synthetic grant to produce summaries for this fixture."


class Feed(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/terms":
            self.send_response(200)
            self.send_header("Content-Length", str(len(TERMS)))
            self.end_headers()
            self.wfile.write(TERMS)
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
        date = formatdate(usegmt=True)
        body = (f"<rss version='2.0'><channel><title>Fixture</title><item><guid>e4-first</guid>"
                f"<title>Synthetic observatory news</title><link>https://93.184.216.34/first</link>"
                f"<description>The synthetic observatory opened today.</description><pubDate>{date}</pubDate>"
                "</item></channel></rss>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/rss+xml")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("ETag", '"e4-v1"')
        self.end_headers()
        self.wfile.write(body)


def serve():
    server = HTTPServer(("93.184.216.34", 443), Feed)
    server.feed_requests = 0
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain("/run/tls/leaf.pem", "/run/tls/leaf.key")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    server.serve_forever()


def db(name):
    return psycopg.connect(Path("/run/secrets", name).read_text().strip())


def seed():
    config = json.loads(Path("/run/fixture/news.json").read_bytes())
    config.update(instance_id=INSTANCE, topics={"include":["observatory"],"exclude":[],"languages":["en"]})
    config["freshness"]["poll_interval_seconds"] = 60
    config["sources"] = [{"source_id":SOURCE_ID,"kind":"rss","url":SOURCE,"enabled":False,
                          "collector":{"max_items_per_run":10,"language_hint":"en","full_text":False},
                          "rights":{"status":"verified","basis":"Synthetic fixture license for summaries",
                                    "license_url":"https://93.184.216.34/terms",
                                    "license_terms_sha256":hashlib.sha256(TERMS).hexdigest(),
                                    "evidence_hashes":[hashlib.sha256(TERMS).hexdigest()],"allowed_uses":["summary"]}}]
    with db("control") as control:
        registry.initialize(control)
        registry.apply_profile_command(control, command_id=str(uuid.uuid4()), actor="fixture-owner",
                                       config=config, expected_revision=None)
        record = registry.get_current_profile(control, INSTANCE)
        registry.set_source_polling_activation(control, command_id=str(uuid.uuid4()), actor="fixture-owner",
                                               instance_id=INSTANCE, expected_profile_revision=record["revision"],
                                               expected_activation_revision=0, state="polling",source_ids=[SOURCE_ID])
    with db("news") as news:
        news_store.initialize(news)


def verify(backoff=False):
    with db("news") as news:
        counts = {}
        for table in ("source_observations","source_cursors","source_poll_events","observations","events"):
            counts[table] = news.execute(f"SELECT count(*) FROM editorial_news.{table} WHERE instance_id=%s",
                                         (INSTANCE,)).fetchone()[0]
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


if __name__ == "__main__":
    {"serve":serve, "seed":seed, "verify":verify, "backoff":lambda:verify(True)}[sys.argv[1]]()
