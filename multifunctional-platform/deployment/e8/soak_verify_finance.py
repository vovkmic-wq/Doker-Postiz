"""Replay the historical finance product against the actual Hub material and draft."""

import json
from soak_finance_projection import project
from soak_feed import SOURCE_ORIGIN
from soak_profile_evidence import matches_document, parser_for, result, stores


def verify(args):
    with stores(args, "finance", "facts", "events") as (dbs, record, settings, pin, material, epoch):
        event, source, body, evidence, _ = project(record, dbs["events"], dbs["facts"], batch_path=args.batch_file,
            instance=args.instance, observation_id=args.observation_id, epoch=epoch)
        legacy = settings.source(material.source_id)
        if (legacy["endpoint"] != source["url"] or not legacy["enabled"] or "main" not in legacy["channel_ids"]
                or not legacy["rights"]["verified"] or legacy["rights"]["evidence_ref"] !=
                "sha256:" + source["rights"]["license_terms_sha256"]):
            raise ValueError("SOAK_FINANCE_SOURCE_BINDING_MISMATCH")
        if (material.title != event["title"] or material.url != event["url"] or event["url"] != SOURCE_ORIGIN + "/materials/" + material.external_id
                or not matches_document(material, pin, body)):
            raise ValueError("SOAK_FINANCE_DRAFT_CONTENT_MISMATCH")
        return result(args, "finance", pin, material, evidence)


if __name__ == "__main__":
    parser = parser_for("finance", ("observation-id",), ("batch-file", "facts-dsn-file", "events-dsn-file"))
    print(json.dumps(verify(parser.parse_args()), sort_keys=True))
