"""Run no-candidate mirror/replay checks inside the paused E8 worker container."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def replay(root: Path, *, instance: str, primary_id: str, mirror_id: str) -> dict:
    """Call the pinned worker function for exact terminal/mirror IDs and prove no effects."""
    if os.environ.get("E8_SYNTHETIC_TRANSPORT") != "1":
        raise ValueError("SOAK_NEWS_REPLAY_SYNTHETIC_ONLY")
    from max_postiz_agent import __version__
    from news_prepare_claims import read_claim
    from news_prepare_runner import _read_dsn, _wait_for_opencode, build_core, prepare_one
    import psycopg
    from sqlalchemy import text

    if __version__ != "0.15.28" or os.environ.get("EDITORIAL_INSTANCE_ID") != instance:
        raise ValueError("SOAK_NEWS_REPLAY_VERSION_OR_SCOPE_INVALID")
    _wait_for_opencode(root, 30)
    core = build_core(root)
    control_dsn = _read_dsn("EDITORIAL_CONTROL_DSN_FILE")
    news_dsn = _read_dsn("EDITORIAL_NEWS_DSN_FILE")
    calls = []
    delegate = core.editor

    class NoInference:
        def run(self, task, context):
            calls.append(task)
            raise ValueError("SOAK_NEWS_REPLAY_UNEXPECTED_MODEL_CALL")

        def __getattr__(self, name):
            return getattr(delegate, name)

    core.editor = NoInference()
    try:
        with psycopg.connect(control_dsn, connect_timeout=5) as control, psycopg.connect(
                news_dsn, connect_timeout=5, autocommit=True) as events:
            if len({control.info.dbname, events.info.dbname, core.db.engine.url.database}) != 3:
                raise ValueError("SOAK_NEWS_REPLAY_DATABASES_NOT_ISOLATED")

            def counts():
                with core.db.session() as session:
                    session.execute(text("SET TRANSACTION READ ONLY"))
                    hub_counts = tuple(session.execute(text(
                        "SELECT (SELECT count(*) FROM materials),(SELECT count(*) FROM drafts),"
                        "(SELECT count(*) FROM draft_revisions),(SELECT count(*) FROM generation_runs)"
                    )).one())
                with events.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM editorial_news.prepare_claims WHERE instance_id=%s",
                                   (instance,))
                    claim_count = cursor.fetchone()[0]
                return hub_counts + (claim_count,)

            before = counts()
            primary_claim = read_claim(events, instance_id=instance, observation_id=primary_id)
            if primary_claim is None or primary_claim.get("state") != "completed":
                raise ValueError("SOAK_NEWS_REPLAY_PRIMARY_NOT_TERMINAL")
            mirror_claim = read_claim(events, instance_id=instance, observation_id=mirror_id)
            if mirror_claim is not None:
                raise ValueError("SOAK_NEWS_REPLAY_MIRROR_ALREADY_CLAIMED")
            mirror_result = prepare_one(core, control, events, instance_id=instance,
                                        observation_id=mirror_id)
            primary_result = prepare_one(core, control, events, instance_id=instance,
                                         observation_id=primary_id)
            after = counts()
            if (mirror_result.get("state") != "no_candidate"
                    or primary_result.get("state") != "no_candidate"
                    or calls or before != after
                    or read_claim(events, instance_id=instance, observation_id=mirror_id) is not None
                    or read_claim(events, instance_id=instance, observation_id=primary_id) != primary_claim):
                raise ValueError("SOAK_NEWS_REPLAY_CREATED_EFFECT")
            return {"primary_state": primary_result["state"], "mirror_state": mirror_result["state"],
                    "model_calls": 0, "hub_counts_before": before[:4], "hub_counts_after": after[:4],
                    "claim_count_before": before[4], "claim_count_after": after[4]}
    finally:
        core.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/srv/editorial"))
    parser.add_argument("--instance", required=True)
    parser.add_argument("--primary-observation-id", required=True)
    parser.add_argument("--mirror-observation-id", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(replay(args.root, instance=args.instance, primary_id=args.primary_observation_id,
                                mirror_id=args.mirror_observation_id), sort_keys=True))
        return 0
    except Exception as exc:
        code = getattr(exc, "code", None)
        if not isinstance(code, str) and isinstance(exc, ValueError) and str(exc).startswith("SOAK_"):
            code = str(exc)
        if not isinstance(code, str) or not code.isupper() or not code.replace("_", "").isalnum():
            code = "SOAK_NEWS_REPLAY_FAILED"
        print(json.dumps({"state": "failed", "code": code}, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
