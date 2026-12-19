"""Re-read a complete recipe's provenance, native normalization, translation and review."""

import json

from recipe_normalizer_worker import _canonical
from recipe_source_rights import review_source_rights
from recipe_task_contract import _validator, validate_c07_result
from recipe_translation_output import build_translation
from soak_c05_reader import read_asset
from soak_profile_evidence import check_window, digest


def normalized(connection, store, workflow_id, epoch):
    commands = connection.execute(
        "SELECT r.command_id FROM s03.resource_revision r JOIN s03.command_receipt c USING(command_id) "
        "WHERE r.kind='workflow' AND r.resource_id=%s AND r.record->>'stage'='normalize' "
        "AND r.record->>'state'='succeeded' AND c.principal_role='S08' LIMIT 2", (workflow_id,)
    ).fetchall()
    if len(commands) != 1:
        raise ValueError("SOAK_RECIPE_NORMALIZATION_NOT_UNIQUE")
    rows = connection.execute(
        "SELECT r.kind,r.resource_id,CASE WHEN h.revision=r.revision THEN h.record_hash ELSE r.record_hash END,"
        "CASE WHEN h.revision=r.revision THEN h.record ELSE r.record END,r.record_hash,r.record,"
        "r.command_id,r.updated_at,c.receipt,r.revision FROM s03.resource_revision r "
        "JOIN s03.resource_head h USING(kind,resource_id) JOIN s03.command_receipt c USING(command_id) "
        "WHERE r.command_id=%s AND r.kind IN ('recipe','workflow') AND h.revision>=r.revision", commands[0]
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
        "SELECT record,record_hash FROM s03.resource_revision WHERE kind='recipe' AND resource_id=%s AND revision=%s",
        next((r[1], r[9] - 1) for r in rows if r[0] == "recipe")
    ).fetchone()
    if not prior or digest(prior[0]) != prior[1]:
        raise ValueError("SOAK_RECIPE_INPUT_REVISION_MISSING")
    by_kind = {row[0]: row[3] for row in rows}
    recipe, workflow = by_kind["recipe"], by_kind["workflow"]
    if workflow["stage"] != "normalize" or workflow["state"] != "succeeded" or workflow["blockers"]:
        raise ValueError("SOAK_RECIPE_NORMALIZATION_INCOMPLETE")
    outputs = {}
    references = {}
    for ref in workflow["evidence"]:
        head, raw = read_asset(store, ref, 8_000_000)
        kind = head["metadata"]["kind"]
        if kind in outputs:
            raise ValueError("SOAK_RECIPE_OUTPUT_AMBIGUOUS")
        outputs[kind] = raw
        references[kind] = ref
    raw = outputs["quality_evidence"]
    parsed = json.loads(raw)
    validate_c07_result(parsed)
    if (parsed["status"] != "normalized" or parsed["recipe"] != recipe or raw != _canonical(parsed) + b"\n"
            or digest(parsed) != workflow["snapshot_hash"]
            or outputs["conversion_map"] != _canonical(parsed["conversion_map"]) + b"\n"
            or parsed["conversion_evidence"] not in workflow["evidence"]):
        raise ValueError("SOAK_RECIPE_NORMALIZATION_MISMATCH")
    return recipe, workflow["snapshot_hash"], command_id, prior[0], references["conversion_map"]


def stage_output(db, store, workflow, stage, role, contract, epoch):
    rows = db.execute(
        "SELECT r.record,r.record_hash,r.updated_at,r.command_id,c.receipt,r.revision "
        "FROM s03.resource_revision r JOIN s03.command_receipt c USING(command_id) "
        "WHERE r.kind='workflow' AND r.resource_id=%s AND r.record->>'stage'=%s "
        "AND r.record->>'state'='succeeded' AND c.principal_role=%s LIMIT 2", (workflow,stage,role)
    ).fetchall()
    if len(rows) != 1:
        raise ValueError("SOAK_RECIPE_MODEL_STAGE_NOT_UNIQUE")
    w, saved_hash, when, command, receipt, revision = rows[0]
    check_window(when, epoch)
    if (digest(w) != saved_hash or w["blockers"] or command != receipt["command_id"]
            or not any(r == {"resource":{"kind":"workflow","id":workflow},"record_hash":saved_hash,
                              "revision":revision} for r in receipt["resources"])):
        raise ValueError("SOAK_RECIPE_MODEL_STAGE_MISMATCH")
    candidates = []
    for ref in w["evidence"]:
        head, raw = read_asset(store, ref, 8_000_000)
        if head["metadata"]["kind"] != "quality_evidence":
            continue
        try:
            doc = json.loads(raw)
        except (ValueError, UnicodeError):
            continue
        if digest(doc) == w["snapshot_hash"] and _validator(contract).is_valid(doc):
            candidates.append(doc)
    if len(candidates) != 1:
        raise ValueError("SOAK_RECIPE_MODEL_OUTPUT_UNAVAILABLE")
    return candidates[0]


def reviewed_translation(db, store, workflow, english, normalized_english, conversion_map, epoch, *,
                         profile=None, candidate=None, current_terms=None):
    translated = stage_output(db, store, workflow, "translate", "S09", "PrepTranslateOutput", epoch)
    review = stage_output(db, store, workflow, "review", "S10", "PrepReviewOutput", epoch)
    replay = build_translation(english,normalized_english,conversion_map,translated["executions"],
                               lambda ref: read_asset(store,ref,8_000_000)[1])
    if replay != translated:
        raise ValueError("SOAK_RECIPE_TRANSLATION_RAW_MISMATCH")
    target = translated["candidate"]
    def revision(recipe):
        return {"recipe_id":recipe["recipe_id"], "revision":recipe["revision"], "sha256":digest(recipe)}
    source_revision, target_revision = revision(english), revision(target)
    if (english["language"] != "en" or target["language"] != "ru" or english["source"] != target["source"]
            or english["recipe_id"] != target["recipe_id"] or target["revision"] <= english["revision"]
            or target["revision"] <= normalized_english["revision"] or translated["conversion_map"] != conversion_map
            or source_revision != translated["english_revision"] or source_revision != review["english_revision"]
            or target_revision != translated["candidate_revision"] or target_revision != review["russian_revision"]
            or review["verdict"] != "approved" or review["language"]["status"] != "pass"
            or any(g["status"] != "pass" for g in review["hard_gates"])):
        raise ValueError("SOAK_RECIPE_VERIFIED_TRANSLATION_REQUIRED")
    head = db.execute("SELECT h.record,h.record_hash,r.record,r.record_hash FROM s03.resource_head h "
                      "JOIN s03.resource_revision r USING(kind,resource_id,revision) "
                      "WHERE h.kind='recipe' AND h.resource_id=%s",(target["recipe_id"],)).fetchone()
    if head != (target,target_revision["sha256"],target,target_revision["sha256"]):
        raise ValueError("SOAK_RECIPE_TRANSLATION_SUPERSEDED")
    reviewer = review["review_execution"]
    for role, execution in [("review",reviewer), *(("translation",x) for x in translated["executions"])]:
        if (execution["model"]["role"] != role or execution["trace"]["finish_reason"] != "stop"
                or (role == "translation" and execution["model"]["weights_sha256"] == reviewer["model"]["weights_sha256"])):
            raise ValueError("SOAK_RECIPE_INDEPENDENT_REVIEW_REQUIRED")
        for field in ("prompt","exact_input","raw"):
            read_asset(store,execution[field],8_000_000)
    for ref in (translated["conversion_map"], review["report"], review["language"]["raw"], review["language"]["input"]):
        read_asset(store,ref,8_000_000)
    from soak_recipe_review import verify_committed_review
    verify_committed_review(db, lambda ref:read_asset(store,ref,8_000_000)[1], store, workflow, translated,
                            normalized_english, review, profile, candidate, current_terms)
    return target, digest(translated), digest(review), review["report"]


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


def project_recipe(state, events, store, record, *, workflow_id, observation_id, candidate_path, instance, epoch):
    projection, _ = project_recipe_with_evidence(
        state, events, store, record, workflow_id=workflow_id, observation_id=observation_id,
        candidate_path=candidate_path, instance=instance, epoch=epoch,
    )
    return projection


def project_recipe_with_evidence(state, events, store, record, *, workflow_id, observation_id, candidate_path,
                                 instance, epoch):
    """Return the E8 projection and the exact C05 references verified for it."""
    if record["config"]["profile"] != "recipes" or record["config"]["instance_id"] != instance:
        raise ValueError("SOAK_RECIPE_INSTANCE_MISMATCH")
    recipe, snapshot, command, prior, conversion = normalized(state, store, workflow_id, epoch)
    candidate = json.loads(candidate_path.read_bytes())
    source = recipe["source"]
    if (candidate["recipe"] != prior or candidate["recipe"]["source"] != source or candidate["recipe"]["recipe_id"] != recipe["recipe_id"]
            or recipe["language"] != "en" or recipe["media"] or candidate["media"]):
        raise ValueError("SOAK_RECIPE_TEXT_SOURCE_MISMATCH")
    grant = next(s for s in record["config"]["sources"] if s["source_id"] == source["source_id"])
    row = events.execute(
        "SELECT o.published_at,p.raw_sha256,o.external_id FROM editorial_news.observations o "
        "JOIN editorial_news.source_observations p ON p.instance_id=o.instance_id AND p.source_id=o.source_id "
        "AND p.created_at=o.received_at WHERE o.instance_id=%s AND o.observation_id=%s AND o.source_id=%s "
        "AND o.canonical_url=%s AND o.gate_accepted AND o.decision='new_event' AND p.observation->>'url'=%s "
        "AND NOT EXISTS (SELECT 1 FROM editorial_news.source_poll_events e WHERE e.instance_id=o.instance_id "
        "AND e.source_id=o.source_id AND e.created_at>=o.received_at AND e.error_code IN "
        "('SOURCE_LICENSE_TERMS_CHANGED','SOURCE_LICENSE_URL_CHANGED'))",
        (instance, observation_id, source["source_id"], source["url"], grant["rights"]["license_url"])
    ).fetchall()
    if len(row) != 1:
        raise ValueError("SOAK_RECIPE_OBSERVATION_UNAVAILABLE")
    check_window(row[0][0], epoch)
    rights = review_source_rights(record["config"], candidate, {"text":row[0][1]}, store)
    if rights["items"]["text"]["decision"] != "evidence_checked":
        raise ValueError("SOAK_RECIPE_GRANT_UNCONFIRMED")
    read_asset(store, candidate["original"], 8_000_000)
    recipe, translation_hash, review_hash, review_report = reviewed_translation(
        state, store, workflow_id, prior, recipe, conversion, epoch,
        profile=record["config"], candidate=candidate, current_terms={"text":row[0][1]},
    )
    evidence = {"instance":instance,"revision":record["revision"],"workflow":workflow_id,
                "snapshot":snapshot,"command":command,"observation":observation_id,"candidate":digest(candidate),
                "terms":row[0][1],"translation":translation_hash,"review":review_hash}
    references = {
        "conversion_map": conversion,
        "review_report": review_report,
        "text_proof": candidate["text_rights"]["proof"],
        "text_terms": candidate["text_rights"]["terms"],
    }
    return (recipe, grant, row[0][2], row[0][0], evidence), references
