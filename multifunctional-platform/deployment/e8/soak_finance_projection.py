"""Project one committed batch and fresh accepted event into a historical test bulletin."""

import json

from artifact_store import VolumeAssetStore
from finance_facts import validate_financial_fact
from finance_ingest_runner import load_staged_batch
from soak_c05_reader import read_asset
from finance_preview import build_persisted_preview
from news_store import read_event_digest
from soak_profile_evidence import check_window


def bulletin(event, preview):
    """Render the historical observations with the reference to the accepted event."""
    return event["title"] + "\n" + event["url"] + "\n\n" + preview["body"]



def verify_source_quotes(batch_path, batch):
    """Bind each historical quote to exact bytes authorized in the instance's C05 volume."""
    instance = batch["instance_id"]
    volume = batch_path.parent.parent / instance
    if not (volume / "manifest.sqlite3").is_file():
        raise ValueError("SOAK_FINANCE_SOURCE_STORE_MISSING")
    store = VolumeAssetStore(volume)
    principal = {"subject": instance, "read_scopes": ["source"]}
    fields = {"period", "instrument", "venue", "metric", "unit", "currency", "value", "market_time"}
    for fact in batch["facts"]:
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


def project(record, events_db, facts, *, batch_path, instance, observation_id, epoch):
    if record["config"]["profile"] != "finance" or record["config"]["instance_id"] != instance:
        raise ValueError("SOAK_FINANCE_INSTANCE_MISMATCH")
    batch = load_staged_batch(batch_path, instance)
    verify_source_quotes(batch_path, batch)
    check_window(batch["checked_at"], epoch)
    preview = build_persisted_preview(facts, batch, now=batch["checked_at"])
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
    evidence = {"instance":instance, "revision":record["revision"], "observation_id":observation_id,
                "event_id":event["event_id"], "event_url":event["url"], "historical_preview":preview["evidence_sha256"]}
    return event, source, bulletin(event, preview), evidence, batch["batch_sha256"]
