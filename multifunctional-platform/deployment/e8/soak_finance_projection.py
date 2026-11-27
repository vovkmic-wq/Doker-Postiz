"""Project one committed batch and fresh accepted event into a historical test bulletin."""

import json

from finance_facts import validate_financial_fact
from finance_ingest_runner import load_staged_batch
from soak_c05_reader import ReadOnlyVolumeAssetStore, read_asset
from finance_preview import build_persisted_preview
from news_store import read_event_digest
from soak_finance_source_message import read_finance_source_message
from soak_profile_evidence import check_window


def bulletin(event, preview):
    """Render only the permitted summary and historical observations with a source link."""
    return event["title"] + "\n" + event["url"] + "\n\n" + preview["body"]



def verify_source_quotes(batch_path, batch, *, facts=None):
    """Bind each historical quote to exact bytes authorized in the instance's C05 volume."""
    instance = batch["instance_id"]
    volume = batch_path.parent.parent / instance
    if not (volume / "manifest.sqlite3").is_file():
        raise ValueError("SOAK_FINANCE_SOURCE_STORE_MISSING")
    checked_facts = batch["facts"] if facts is None else facts
    if not isinstance(checked_facts, list) or len(checked_facts) > 1000:
        raise ValueError("SOAK_FINANCE_SOURCE_FACTS_INVALID")
    principal = {"subject": instance, "read_scopes": ["source"]}
    fields = {"period", "instrument", "venue", "metric", "unit", "currency", "value", "market_time"}
    with ReadOnlyVolumeAssetStore(volume) as store:
        for fact in checked_facts:
            digest = fact["source"]["content_sha256"]
            path = batch_path.parent / ("source-" + digest + ".json")
            if not path.exists() and len(batch["facts"]) == 1:
                path = batch_path.parent / "source-receipt.json"
            if not path.is_file() or path.stat().st_size > 4096:
                raise ValueError("SOAK_FINANCE_SOURCE_RECEIPT_MISSING")
            receipt = json.loads(path.read_bytes())
            if receipt.get("sha256") != digest:
                raise ValueError("SOAK_FINANCE_SOURCE_RECEIPT_MISMATCH")
            ref = {key: receipt[key] for key in ("asset_id", "revision", "sha256")}
            head, original = read_asset(store, ref, 65536, principal=principal)
            if head["receipt_id"] != receipt.get("receipt_id") or head["byte_length"] != receipt.get("size_bytes"):
                raise ValueError("SOAK_FINANCE_SOURCE_RECEIPT_MISMATCH")
            quote = json.loads(original)
            if not isinstance(quote, dict) or set(quote) != fields or validate_financial_fact({**fact, **quote}) != fact:
                raise ValueError("SOAK_FINANCE_SOURCE_QUOTE_MISMATCH")


def _persisted_peer_facts(connection, batch):
    """Read the exact committed semantic peer set used by the finance preview."""
    instance = batch["instance_id"]
    requested = {fact["fact_id"]: fact for fact in batch["facts"]}
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        cursor.execute(
            "SELECT fact FROM editorial_finance.facts WHERE instance_id=%s AND semantic_key_sha256 IN "
            "(SELECT semantic_key_sha256 FROM editorial_finance.facts WHERE instance_id=%s AND fact_id=ANY(%s)) "
            "ORDER BY fact_id LIMIT 1001",
            (instance, instance, list(requested)),
        )
        facts = [row[0] for row in cursor.fetchall()]
    if len(facts) > 1000:
        raise ValueError("FINANCE_PREVIEW_TOO_MANY_RELATED_FACTS")
    committed = {fact["fact_id"]: fact for fact in facts}
    if any(committed.get(key) != value for key, value in requested.items()):
        raise ValueError("FINANCE_PREVIEW_BATCH_NOT_COMMITTED")
    return facts


def verify_peer_source_quotes(batch_path, batch, facts_connection, preview):
    """Bind every peer fact in the rendered bulletin to its own scoped C05 quote bytes."""
    peer_facts = _persisted_peer_facts(facts_connection, batch)
    from hashlib import sha256
    from finance_batch import batch_digest
    from finance_preview import build_finance_historical_preview

    now = batch["checked_at"]
    projection = {**batch, "facts": peer_facts, "checked_at": now.isoformat()}
    projection["batch_sha256"] = batch_digest(projection)
    policy = {"version": "finance-bulletin-v1", "ttl_seconds": batch["ttl_seconds"],
              "max_facts": 1000, "instruments": [], "metrics": []}
    replay = build_finance_historical_preview(
        projection, expected_instance_id=batch["instance_id"], now=now, policy=policy,
    )
    evidence = replay["evidence"]
    evidence["version"] = replay["version"] = "finance-persisted-preview-v1"
    evidence["input_batch_sha256"] = batch["batch_sha256"]
    evidence["input_checked_at"] = batch["checked_at"].isoformat()
    replay_digest = sha256(
        json.dumps(evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                   allow_nan=False).encode("utf-8")
    ).hexdigest()
    replay.update(evidence_sha256=replay_digest, preview_id="sha256:" + replay_digest)
    if (replay != preview
            or sorted(fact["fact_id"] for fact in peer_facts)
            != sorted(row["fact_id"] for row in preview.get("facts", []))):
        raise ValueError("SOAK_FINANCE_PEER_SNAPSHOT_MISMATCH")
    verify_source_quotes(batch_path, batch, facts=peer_facts)


def project(record, events_db, facts, *, batch_path, instance, observation_id, epoch):
    if record["config"]["profile"] != "finance" or record["config"]["instance_id"] != instance:
        raise ValueError("SOAK_FINANCE_INSTANCE_MISMATCH")
    batch = load_staged_batch(batch_path, instance)
    verify_source_quotes(batch_path, batch)
    check_window(batch["checked_at"], epoch)
    preview = build_persisted_preview(facts, batch, now=batch["checked_at"])
    verify_peer_source_quotes(batch_path, batch, facts, preview)
    allowed = {s["source_id"]: s for s in record["config"]["sources"]}
    for fact in preview["evidence"]["source_evidence"]:
        source = allowed.get(fact["source_id"], {})
        rights = source.get("rights", {})
        if (rights.get("status") != "verified" or "summary" not in rights.get("allowed_uses", [])
                or fact["rights_status"] != "verified" or fact["rights_evidence_sha256"] not in rights["evidence_hashes"]):
            raise ValueError("SOAK_FINANCE_RIGHTS_UNCONFIRMED")
    events = read_event_digest(events_db, record, observation_id=observation_id)["events"]
    selected = [e for e in events if e["observation_id"] == observation_id and e["decision"] == "new_event"]
    if len(selected) != 1 or not preview["facts"] or preview["state"] != "historical_review":
        raise ValueError("SOAK_FINANCE_PREVIEW_INCOMPLETE")
    event = selected[0]
    check_window(event["event_time"], epoch)
    source = allowed[event["source_id"]]
    source_message, source_proof = read_finance_source_message(events_db, record, observation_id)
    published_at = source_message.published_at.timestamp() if hasattr(source_message.published_at, "timestamp") else float(source_message.published_at)
    if (source_message.external_id != event["url"].rsplit("/", 1)[-1]
            or source_message.title != event["title"] or source_message.url != event["url"]
            or source_proof["source_id"] != event["source_id"] or published_at != float(event["event_time"])):
        raise ValueError("SOAK_FINANCE_SOURCE_MESSAGE_EVENT_MISMATCH")
    evidence = {"instance":instance, "revision":record["revision"], "observation_id":observation_id,
                "event_id":event["event_id"], "event_url":event["url"], "historical_preview":preview["evidence_sha256"],
                "source_message": {"external_id":source_message.external_id, "title":source_message.title,
                                   "body_sha256":source_proof["body_sha256"], "url":source_message.url,
                                   "published_at":source_message.published_at.isoformat()
                                       if hasattr(source_message.published_at, "isoformat") else source_message.published_at,
                                   "provenance":source_proof}}
    return event, source, bulletin(event, preview), evidence, batch["batch_sha256"]
