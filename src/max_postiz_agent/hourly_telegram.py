"""Pair two destination approvals for one reviewed reserve article."""

from copy import deepcopy

from sqlalchemy import select

from .config import AgentError, fingerprint
from .db import Audit, now
from .hub_models import Dispatch, Target, TargetApproval, Variant
from .server_models import EditorialControl
from .server_state import CONTROL_ID, target_pause_state

ACTOR = "hourly_article_telegram"
LINK = "hourly_telegram"
OPTION = "hourly_mirror_of"


def target_for(core, session, max_target_id, *, lock=False):
    configs = [entry for entry in core.publishing["targets"]
               if entry.get("options", {}).get(OPTION) == max_target_id]
    if not configs:
        return None
    if len(configs) != 1:
        raise AgentError("ARTICLE_TELEGRAM_TARGET_INVALID", 409)
    config = configs[0]
    query = select(Target).where(Target.id == config["id"])
    target = session.scalar(query.with_for_update() if lock else query)
    if (target is None or target.platform != "telegram" or target.route != "telegram_api"
            or target.binding_hash != fingerprint({"target": config, "editorial_config": core.settings.hash})
            or target.options.get(OPTION) != max_target_id):
        raise AgentError("ARTICLE_TELEGRAM_TARGET_INVALID", 409)
    control = session.get(EditorialControl, CONTROL_ID) if target.paused else None
    # If a pause races staging, keep the exact approval pair. The sender still
    # sees the paused destination and never claims its dispatch.
    if not target.enabled or target.paused and not (
            control and target_pause_state(control.runtime, target.id)["active"]):
        raise AgentError("ARTICLE_TELEGRAM_TARGET_UNAVAILABLE", 409)
    return target


def preflight(core, session, primary, max_target, due_at, policy):
    if primary.metadata_json.get("reserve_contract") != "article-reserve-v1":
        return None
    target = target_for(core, session, max_target.id, lock=True)
    if target is None:
        return None
    if (max_target.platform != "max" or max_target.route != "max_browser"
            or target.profile_id != max_target.profile_id):
        raise AgentError("ARTICLE_TELEGRAM_TARGET_INVALID", 409)
    from .hub import ACTIVE

    from .telegram_unknown import blocking

    if blocking(session, list(session.scalars(select(Dispatch).join(Variant).where(
            Variant.target_id == target.id, Dispatch.state.in_(ACTIVE))))):
        raise AgentError("ARTICLE_OUTSTANDING_DELIVERY", 409)
    if session.scalar(select(Variant.id).where(
            Variant.target_id == target.id, Variant.draft_id == primary.draft_id)):
        raise AgentError("ARTICLE_TELEGRAM_VARIANT_EXISTS", 409)
    variant = Variant(
        draft_id=primary.draft_id, target_id=target.id, revision=1,
        title=primary.title, body=primary.body, media=deepcopy(primary.media),
        sources=deepcopy(primary.sources), metadata_json=deepcopy(primary.metadata_json),
        source_revision=primary.source_revision, config_hash=primary.config_hash,
        binding_hash=target.binding_hash,
    )
    core._quality(session, variant, target)
    limits = {**policy, "target_id": target.id}
    core._check_schedule_limits(session, variant, target, due_at, automatic_policy=limits)
    from .article_cycle import HourlyArticleCycle

    HourlyArticleCycle(core)._cadence(limits, due_at)
    return variant, target


def create(core, session, pair, primary, policy):
    variant, target = pair
    variant.metadata_json[LINK] = {
        "dispatch_id": primary.id, "snapshot_hash": primary.snapshot_hash,
        "min_gap_seconds": policy["min_gap_seconds"], "max_per_day": policy["max_per_day"],
    }
    session.add(variant)
    session.flush()
    core._history(session, variant, target, ACTOR)
    core._save_approval(session, variant, core.snapshot(variant, target), primary.due_at, ACTOR)


def _approved(dispatch, approval, variant, target, snapshot, actor):
    return (approval is not None and not approval.revoked and approval.actor == actor
            and approval.variant_id == variant.id
            and approval.revision == dispatch.revision == variant.revision
            and approval.scheduled_at == dispatch.due_at
            and dispatch.snapshot == snapshot(variant, target)
            and approval.snapshot_hash == dispatch.snapshot_hash
            == fingerprint({"content": dispatch.snapshot, "due_at": dispatch.due_at}))


def check_pair(session, companion, target, dispatch, approval, *, snapshot):
    """Check both frozen destination approvals against the same reviewed article."""
    return _check_pair(session, companion, target, dispatch, approval, snapshot=snapshot, retired_primary=False)


def _check_pair(session, companion, target, dispatch, approval, *, snapshot, retired_primary):
    from .automatic_policy import POLICY_ACTOR

    link = companion.metadata_json.get(LINK)
    if not isinstance(link, dict) or not isinstance(link.get("dispatch_id"), str):
        raise AgentError("ARTICLE_TELEGRAM_APPROVAL_STALE", 409)
    primary = session.get(Dispatch, link["dispatch_id"])
    if primary is None:
        raise AgentError("ARTICLE_TELEGRAM_APPROVAL_STALE", 409)
    original = session.get(Variant, primary.variant_id)
    original_target = session.get(Target, original.target_id)
    original_approval = session.get(TargetApproval, primary.approval_id)
    reviews = list(session.scalars(select(Audit).where(
        Audit.entity == primary.approval_id, Audit.action == "hourly_article_policy_review",
    )))
    metadata = {key: value for key, value in companion.metadata_json.items() if key != LINK}
    if (target.platform != "telegram" or target.route != "telegram_api"
            or target.options.get(OPTION) != original_target.id
            or target.profile_id != original_target.profile_id
            or original_target.platform != "max" or original_target.route != "max_browser"
            or original.draft_id != companion.draft_id
            or original.metadata_json.get("reserve_contract") != "article-reserve-v1"
            or metadata != (primary.snapshot["metadata"] if retired_primary else original.metadata_json)
            or any(getattr(companion, key) != getattr(original, key)
                   for key in ("title", "body", "media", "sources", "source_revision", "config_hash"))
            or (not retired_primary and not _approved(
                primary, original_approval, original, original_target, snapshot, POLICY_ACTOR))
            or not _approved(dispatch, approval, companion, target, snapshot, ACTOR)
            or dispatch.due_at != primary.due_at or primary.snapshot_hash != link.get("snapshot_hash")
            or len(reviews) != 1 or reviews[0].actor != POLICY_ACTOR
            or reviews[0].details.get("snapshot_hash") != primary.snapshot_hash
            or type(link.get("min_gap_seconds")) is not int or link["min_gap_seconds"] < 3600
            or type(link.get("max_per_day")) is not int or not 1 <= link["max_per_day"] <= 24):
        raise AgentError("ARTICLE_TELEGRAM_APPROVAL_STALE", 409)
    return primary


def validate_dispatch(core, session, variant, target, dispatch, approval):
    check_pair(session, variant, target, dispatch, approval, snapshot=core.snapshot)
    if dispatch.state == "pending" and now() - dispatch.due_at > 3600:
        raise AgentError("ARTICLE_AUTOMATIC_SLOT_EXPIRED", 409)
    from .article_cycle import HourlyArticleCycle

    limits = {**variant.metadata_json[LINK], "target_id": target.id}
    HourlyArticleCycle(core)._cadence(limits, now())
