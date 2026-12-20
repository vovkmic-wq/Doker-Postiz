"""Compile an auditable source-poll activation plan from a paused revision.

This policy boundary has no database, network, worker, target or publisher side
effects. A caller must persist the returned exact plan before executing it.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from registry import canonical_config


_TEXT_USES = {"summary", "full_translation", "full_repost"}


def compile_source_activation(
    profile: dict[str, Any],
    *,
    profile_revision: str,
    expected_profile_revision: str,
    command_id: str,
    actor: str,
    state: str,
    source_ids: list[str],
) -> dict[str, Any]:
    """Validate a manual poll-only activation against one exact paused profile.

    The profile remains immutable and paused. ``polling`` means a future
    worker may fetch only the selected sources; it grants no preparation,
    target, approval, publication or automatic scheduling capability.
    """
    try:
        _, calculated_revision = canonical_config(profile)
    except (TypeError, ValueError):
        raise ValueError("ACTIVATION_PROFILE_INVALID") from None
    if (
        not isinstance(profile_revision, str)
        or not re.fullmatch(r"sha256:[a-f0-9]{64}", profile_revision)
        or profile_revision != calculated_revision
        or expected_profile_revision != profile_revision
    ):
        raise ValueError("ACTIVATION_PROFILE_REVISION_CONFLICT")
    if not isinstance(command_id, str) or not re.fullmatch(
        r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
        command_id,
    ):
        raise ValueError("ACTIVATION_COMMAND_ID_INVALID")
    if not isinstance(actor, str) or not actor.strip() or len(actor) > 128:
        raise ValueError("ACTIVATION_ACTOR_INVALID")
    if not isinstance(state, str) or state not in {"paused", "polling"}:
        raise ValueError("ACTIVATION_STATE_INVALID")
    if not isinstance(source_ids, list) or len(source_ids) > 100:
        raise ValueError("ACTIVATION_SOURCES_INVALID")
    if any(not isinstance(source_id, str)
           or not re.fullmatch(r"[a-z][a-z0-9-]{1,47}", source_id)
           for source_id in source_ids):
        raise ValueError("ACTIVATION_SOURCES_INVALID")
    if len(set(source_ids)) != len(source_ids):
        raise ValueError("ACTIVATION_SOURCES_DUPLICATED")
    if state == "paused" and source_ids:
        raise ValueError("PAUSED_ACTIVATION_HAS_SOURCES")
    if state == "polling" and not source_ids:
        raise ValueError("POLLING_ACTIVATION_EMPTY")

    by_id = {source["source_id"]: source for source in profile["sources"]}
    if any(source_id not in by_id for source_id in source_ids):
        raise ValueError("ACTIVATION_SOURCE_UNKNOWN")
    selected = []
    for source_id in sorted(source_ids):
        source = by_id[source_id]
        if source["kind"] == "xml" or (
            source["kind"] in {"telegram", "max"} and "inbox_reader" not in source
        ):
            raise ValueError("ACTIVATION_SOURCE_REQUIRES_DEDICATED_IMPORTER")
        rights = source["rights"]
        if rights["status"] != "verified" or not rights["evidence_hashes"]:
            raise ValueError("ACTIVATION_SOURCE_RIGHTS_UNVERIFIED")
        if not _TEXT_USES.intersection(rights["allowed_uses"]):
            raise ValueError("ACTIVATION_SOURCE_TEXT_USE_NOT_ALLOWED")
        if source["kind"] in {"rss", "api", "html"} and not isinstance(
            source.get("article_url_policy"), dict
        ):
            raise ValueError("ACTIVATION_SOURCE_URL_POLICY_REQUIRED")
        # Keep the stored revision unchanged. This copy is explicitly runtime
        # scope and cannot be re-saved as a profile revision.
        selected.append({"source_id": source_id, "source_config_sha256": hashlib.sha256(
            json.dumps(source, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False).encode("utf-8")
        ).hexdigest()})

    plan = {
        "schema": "SourcePollActivationPlan/v1",
        "command_id": command_id.lower(),
        "actor": actor.strip(),
        "instance_id": profile["instance_id"],
        "profile_revision": profile_revision,
        "state": state,
        "sources": selected,
        "capabilities": ["fetch_sources"] if state == "polling" else [],
    }
    canonical = json.dumps(plan, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"), allow_nan=False).encode("utf-8")
    plan["plan_sha256"] = hashlib.sha256(canonical).hexdigest()
    return plan
