"""Replay a C03 normalization commit, the corresponding C05 bytes and source permission."""

import json

from recipe_normalizer_worker import _canonical
from recipe_source_rights import review_source_rights
from recipe_task_contract import validate_c07_result
from soak_c05_reader import open_store, read_asset
from soak_profile_evidence import check_window, digest, parser_for, result, stores


def normalized(connection, store, workflow_id, epoch):
    rows = connection.execute(
        "SELECT h.kind,h.resource_id,h.record_hash,h.record,r.record_hash,r.record,r.command_id,r.updated_at,"
        "c.receipt,h.revision FROM s03.resource_head h JOIN s03.resource_revision r USING(kind,resource_id,revision) "
        "JOIN s03.command_receipt c USING(command_id) WHERE r.command_id=(SELECT w.command_id FROM "
        "s03.resource_head x JOIN s03.resource_revision w USING(kind,resource_id,revision) "
        "WHERE x.kind='workflow' AND x.resource_id=%s) AND h.kind IN ('recipe','workflow')", (workflow_id,)
    ).fetchall()
    if len(rows) != 2 or {r[0] for r in rows} != {"recipe", "workflow"}:
        raise ValueError("SOAK_RECIPE_COMMIT_MISSING")
    for kind, identifier, current_hash, current, saved_hash, saved, command_id, timestamp, receipt, revision in rows:
        check_window(timestamp, epoch)
        if (current != saved or current_hash != saved_hash or digest(current) != current_hash
                or command_id != receipt["command_id"] or not any(
                    entry["resource"] == {"kind": kind, "id": identifier} and entry["record_hash"] == current_hash
                    and entry["revision"] == revision
                    for entry in receipt["resources"])):
            raise ValueError("SOAK_RECIPE_COMMIT_MISMATCH")
    prior = connection.execute(
        "SELECT p.record,p.record_hash FROM s03.resource_head h JOIN s03.resource_revision p "
        "ON p.kind=h.kind AND p.resource_id=h.resource_id AND p.revision=h.revision-1 "
        "WHERE h.kind='recipe' AND h.resource_id=%s", (next(r[1] for r in rows if r[0]=="recipe"),)
    ).fetchone()
    if not prior or digest(prior[0]) != prior[1]:
        raise ValueError("SOAK_RECIPE_INPUT_REVISION_MISSING")
    by_kind = {row[0]: row[3] for row in rows}
    recipe, workflow = by_kind["recipe"], by_kind["workflow"]
    if workflow["stage"] != "normalize" or workflow["state"] != "succeeded" or workflow["blockers"]:
        raise ValueError("SOAK_RECIPE_NORMALIZATION_INCOMPLETE")
    outputs = {}
    for ref in workflow["evidence"]:
        head, raw = read_asset(store, ref, 8_000_000)
        kind = head["metadata"]["kind"]
        if kind in outputs:
            raise ValueError("SOAK_RECIPE_OUTPUT_AMBIGUOUS")
        outputs[kind] = raw
    raw = outputs["quality_evidence"]
    parsed = json.loads(raw)
    validate_c07_result(parsed)
    if (parsed["status"] != "normalized" or parsed["recipe"] != recipe or raw != _canonical(parsed) + b"\n"
            or digest(parsed) != workflow["snapshot_hash"]
            or outputs["conversion_map"] != _canonical(parsed["conversion_map"]) + b"\n"
            or parsed["conversion_evidence"] not in workflow["evidence"]):
        raise ValueError("SOAK_RECIPE_NORMALIZATION_MISMATCH")
    return recipe, workflow["snapshot_hash"], command_id, prior[0]


def render(recipe):
    def amount(field):
        if not field:
            return ""
        return " ".join(str(field[k]) for k in ("quantity", "unit") if k in field)
    lines = [recipe["title"]]
    if recipe.get("equipment"):
        lines.append("Оборудование: " + ", ".join(recipe["equipment"]))
    if "duration_seconds" in recipe:
        lines.append(f'Общее время: {recipe["duration_seconds"]} с')
    if "servings" in recipe:
        lines.append("Порций: " + recipe["servings"])
    for ingredient in recipe["ingredients"]:
        lines.append(" ".join(filter(None, (ingredient["name"], amount(ingredient.get("amount")), ingredient.get("note")))))
    for step in sorted(recipe["steps"], key=lambda s: s["position"]):
        line = f'{step["position"]}. {step["text"]}'
        if "temperature" in step:
            line += " " + amount(step["temperature"])
        if "duration_seconds" in step:
            line += f' ({step["duration_seconds"]} с)'
        lines.append(line)
    lines.append(recipe["source"]["url"])
    return "\n".join(lines)


def verify(args):
    with (stores(args, "recipes", "state", "events") as (dbs, record, settings, pin, material, epoch),
          open_store(args.token_file) as store):
        recipe, snapshot, command, prior = normalized(dbs["state"], store, args.workflow_id, epoch)
        candidate = json.loads(args.candidate_file.read_bytes())
        source = recipe["source"]
        if (candidate["recipe"] != prior or candidate["recipe"]["source"] != source or candidate["recipe"]["recipe_id"] != recipe["recipe_id"]
                or recipe["language"] != "ru" or recipe["media"] or candidate["media"]):
            raise ValueError("SOAK_RECIPE_TEXT_SOURCE_MISMATCH")
        grant = next(s for s in record["config"]["sources"] if s["source_id"] == source["source_id"])
        row = dbs["events"].execute(
            "SELECT o.published_at,p.raw_sha256 FROM editorial_news.observations o "
            "JOIN editorial_news.source_observations p ON p.instance_id=o.instance_id AND p.source_id=o.source_id "
            "AND p.created_at=o.received_at WHERE o.instance_id=%s AND o.observation_id=%s AND o.source_id=%s "
            "AND o.canonical_url=%s AND o.gate_accepted AND o.decision='new_event' AND p.observation->>'url'=%s "
            "AND NOT EXISTS (SELECT 1 FROM editorial_news.source_poll_events e WHERE e.instance_id=o.instance_id "
            "AND e.source_id=o.source_id AND e.created_at>=o.received_at AND e.error_code IN "
            "('SOURCE_LICENSE_TERMS_CHANGED','SOURCE_LICENSE_URL_CHANGED'))",
            (args.instance, args.observation_id, source["source_id"], source["url"], grant["rights"]["license_url"])
        ).fetchall()
        if len(row) != 1:
            raise ValueError("SOAK_RECIPE_OBSERVATION_UNAVAILABLE")
        check_window(row[0][0], epoch)
        rights = review_source_rights(record["config"], candidate, {"text":row[0][1]}, store)
        if rights["items"]["text"]["decision"] != "evidence_checked":
            raise ValueError("SOAK_RECIPE_GRANT_UNCONFIRMED")
        read_asset(store, candidate["original"], 8_000_000)
        if (settings.source(material.source_id)["endpoint"] != grant["url"] or material.url != source["url"]
                or material.title != recipe["title"] or pin["draft"]["title"] != recipe["title"]
                or material.text != render(recipe) or pin["draft"]["body"] != material.text):
            raise ValueError("SOAK_RECIPE_DRAFT_CONTENT_MISMATCH")
        return result(args, "recipes", pin, material, {"instance":args.instance, "revision":record["revision"],
                      "workflow":args.workflow_id,"snapshot":snapshot,"command":command,"observation":args.observation_id,
                      "candidate":digest(candidate),"terms":row[0][1]})


if __name__ == "__main__":
    parser = parser_for("recipes", ("observation-id", "workflow-id"),
                        ("state-dsn-file", "events-dsn-file", "candidate-file", "token-file"))
    print(json.dumps(verify(parser.parse_args()),sort_keys=True))
