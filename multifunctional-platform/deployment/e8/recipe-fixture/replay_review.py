"""Reproduce an isolated VM113 recipe review from saved C03 revisions and original C05 bytes."""

import argparse
import json
from pathlib import Path

import psycopg

from recipe_normalizer_worker import _sha
from recipe_translation_output import build_translation
from recept_asset_store import ReceptAssetStore
from recept_http import ReceptHTTPClient
from soak_c05_reader import read_asset
from soak_recipe_review import verify_committed_review


def replay_database(db, read, store, dossier, workflow_id):
    records = db.execute(
        "SELECT r.record,r.record_hash,c.principal_role FROM s03.resource_revision r "
        "JOIN s03.command_receipt c USING(command_id) WHERE r.kind='workflow' AND r.resource_id=%s "
        "AND r.record->>'state' IN ('succeeded','rejected') AND r.record->>'stage' IN ('translate','review')",
        (workflow_id,),
    ).fetchall()
    documents = {}
    for record, digest, role in records:
        stage = record["stage"]
        if (
            role != {"translate": "S09", "review": "S10"}[stage]
            or stage in documents
            or _sha(record) != digest
        ):
            raise ValueError("RECIPE_FIXTURE_STAGE_PROVENANCE_INVALID")
        (ref,) = record["evidence"]
        document = json.loads(read(ref))
        if ref["sha256"] != record["snapshot_hash"] or _sha(document) != record["snapshot_hash"]:
            raise ValueError("RECIPE_FIXTURE_STAGE_HASH_MISMATCH")
        documents[stage] = document
    result = documents["review"]
    snapshots = db.execute(
        "SELECT DISTINCT task_snapshot FROM s03.effect_allowance WHERE step='translate_generate' "
        "AND task_snapshot->>'workflow_id'=%s",
        (workflow_id,),
    ).fetchall()
    ((translate_task,),) = snapshots
    payload = translate_task["payload"]
    normalized = payload["normalized_english"]
    translated = documents["translate"]
    replayed = build_translation(
        payload["english"], normalized, payload["conversion_map"], translated["executions"], read
    )
    if replayed != translated:
        raise ValueError("RECIPE_FIXTURE_TRANSLATION_RAW_MISMATCH")
    verify_committed_review(
        db,
        read,
        store,
        workflow_id,
        translated,
        normalized,
        result,
        dossier["profile"],
        dossier["candidate"],
        dossier["current_terms"],
    )
    return {
        "verdict": result["verdict"],
        "translation_sha256": _sha(translated),
        "report_sha256": result["report"]["sha256"],
        "runtime_raw_sha256": result["review_execution"]["raw"]["sha256"],
        "findings": len(result["findings"]),
    }


def replay(dsn_file, token_file, dossier_file, workflow_id):
    dossier = json.loads(dossier_file.read_bytes())
    client = ReceptHTTPClient(
        role="S02",
        services={"artifact-store": "http://artifact-store:8000"},
        tokens={"orchestrator": token_file.read_text().strip()},
    )
    store = ReceptAssetStore(client)

    def read(ref):
        return read_asset(store, ref, 8_000_000)[1]

    try:
        with psycopg.connect(dsn_file.read_text().strip()) as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            return replay_database(db, read, store, dossier, workflow_id)
    finally:
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dsn-file", "token-file", "dossier-file"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--workflow-id", required=True)
    print(json.dumps(replay(**vars(parser.parse_args())), sort_keys=True))
