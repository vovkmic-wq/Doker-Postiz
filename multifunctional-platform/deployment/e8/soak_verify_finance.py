"""Reproduce the hourly historical bulletin from committed facts, rights and an accepted event."""

import json
from finance_ingest_runner import load_staged_batch
from finance_preview import build_persisted_preview
from news_store import read_event_digest
from soak_profile_evidence import check_window, parser_for, result, stores


def bulletin(event, preview):
    """Render the historical observations with the reference to the accepted event."""
    return event["title"] + "\n" + event["url"] + "\n\n" + preview["body"]


def verify(args):
    with stores(args, "finance", "facts", "events") as (dbs, record, settings, pin, material, epoch):
        batch = load_staged_batch(args.batch_file, args.instance)
        check_window(batch["checked_at"], epoch)
        preview = build_persisted_preview(dbs["facts"], batch, now=batch["checked_at"])
        allowed = {s["source_id"]: s for s in record["config"]["sources"]}
        for fact in preview["evidence"]["source_evidence"]:
            source = allowed.get(fact["source_id"], {})
            rights = source.get("rights", {})
            if (rights.get("status") != "verified" or "summary" not in rights.get("allowed_uses", [])
                    or fact["rights_status"] != "verified" or fact["rights_evidence_sha256"] not in rights["evidence_hashes"]):
                raise ValueError("SOAK_FINANCE_RIGHTS_UNCONFIRMED")
        events = read_event_digest(dbs["events"], record)["events"]
        selected = [e for e in events if e["observation_id"] == args.observation_id and e["decision"] == "new_event"]
        if len(selected) != 1 or not preview["facts"] or preview["state"] != "historical_review":
            raise ValueError("SOAK_FINANCE_PREVIEW_INCOMPLETE")
        event = selected[0]
        check_window(event["event_time"], epoch)
        source = allowed[event["source_id"]]
        legacy = settings.source(material.source_id)
        if (legacy["endpoint"] != source["url"] or not legacy["enabled"] or "main" not in legacy["channel_ids"]
                or not legacy["rights"]["verified"] or legacy["rights"]["evidence_ref"] !=
                "sha256:" + source["rights"]["license_terms_sha256"]):
            raise ValueError("SOAK_FINANCE_SOURCE_BINDING_MISMATCH")
        body = bulletin(event, preview)
        if (material.title != event["title"] or material.url != event["url"] or material.text != body
                or pin["draft"]["body"] != body or pin["draft"]["title"] != material.title):
            raise ValueError("SOAK_FINANCE_DRAFT_CONTENT_MISMATCH")
        return result(args, "finance", pin, material, {"instance": args.instance, "revision": record["revision"],
                      "observation_id": args.observation_id, "event_id": event["event_id"],
                      "event_url": event["url"], "historical_preview": preview["evidence_sha256"]})


if __name__ == "__main__":
    parser = parser_for("finance", ("observation-id",), ("batch-file", "facts-dsn-file", "events-dsn-file"))
    print(json.dumps(verify(parser.parse_args()), sort_keys=True))
