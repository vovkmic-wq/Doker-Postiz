"""Project one committed batch and fresh accepted event into a historical test bulletin."""

from finance_ingest_runner import load_staged_batch
from finance_preview import build_persisted_preview
from news_store import read_event_digest
from soak_profile_evidence import check_window


def bulletin(event, preview):
    """Render the historical observations with the reference to the accepted event."""
    return event["title"] + "\n" + event["url"] + "\n\n" + preview["body"]



def project(record, events_db, facts, *, batch_path, instance, observation_id, epoch):
    if record["config"]["profile"] != "finance" or record["config"]["instance_id"] != instance:
        raise ValueError("SOAK_FINANCE_INSTANCE_MISMATCH")
    batch = load_staged_batch(batch_path, instance)
    check_window(batch["checked_at"], epoch)
    preview = build_persisted_preview(facts, batch, now=batch["checked_at"])
    allowed = {s["source_id"]: s for s in record["config"]["sources"]}
    for fact in preview["evidence"]["source_evidence"]:
        source = allowed.get(fact["source_id"], {})
        rights = source.get("rights", {})
        if (rights.get("status") != "verified" or "summary" not in rights.get("allowed_uses", [])
                or fact["rights_status"] != "verified" or fact["rights_evidence_sha256"] not in rights["evidence_hashes"]):
            raise ValueError("SOAK_FINANCE_RIGHTS_UNCONFIRMED")
    events = read_event_digest(events_db, record)["events"]
    selected = [e for e in events if e["observation_id"] == observation_id and e["decision"] == "new_event"]
    if len(selected) != 1 or not preview["facts"] or preview["state"] != "historical_review":
        raise ValueError("SOAK_FINANCE_PREVIEW_INCOMPLETE")
    event = selected[0]
    check_window(event["event_time"], epoch)
    source = allowed[event["source_id"]]
    evidence = {"instance":instance, "revision":record["revision"], "observation_id":observation_id,
                "event_id":event["event_id"], "event_url":event["url"], "historical_preview":preview["evidence_sha256"]}
    return event, source, bulletin(event, preview), evidence, batch["batch_sha256"]
