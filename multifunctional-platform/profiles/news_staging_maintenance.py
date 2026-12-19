"""Plan a bounded NEWS RU staging batch for the separate C05 maintenance role."""

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

from artifact_store import AssetError, VolumeAssetStore


def plan(store: VolumeAssetStore, principal: dict, *, limit: int = 32) -> list[dict]:
    """Return exact upload references, oldest first. Never authorize a purge."""
    owner, _ = store._principal(principal, "maintenance", write=True)
    if owner != "news-worker:news-ru-production-vm113":
        raise AssetError("ACCESS_DENIED")
    if type(limit) is not int or not 1 <= limit <= 32:
        raise AssetError("INPUT_INVALID")
    cutoff = datetime.now(timezone.utc) - timedelta(days=1)
    batch = []
    with store._db() as db:
        rows = db.execute(
            """SELECT upload_id,record FROM uploads
               WHERE owner=? AND scope='source' AND mode='create' AND state='finalized'
               AND operation_id LIKE 'raw-%' ORDER BY expires_at,upload_id""",
            (owner,),
        )
        for uid, raw in rows:
            if not re.fullmatch(r"upl-[0-9a-f]{32}", uid):
                raise AssetError("INPUT_INVALID")
            path = store.stage / uid
            if path.parent != store.stage or path.is_symlink():
                raise AssetError("STAGING_RECLAIM_UNEXPECTED_FILE")
            if not path.is_dir():
                continue
            record = json.loads(raw)
            finalized = datetime.fromisoformat(record["finalized_at"].replace("Z", "+00:00"))
            if finalized.tzinfo is None or finalized > cutoff:
                continue
            batch.append({
                "upload_id": uid, "asset": record["asset"],
                "receipt_sha256": hashlib.sha256(raw.encode()).hexdigest(),
            })
            if len(batch) == limit:
                break
    return batch


def reclaim_one(store: VolumeAssetStore, principal: dict, item: dict) -> dict:
    """Apply one exact planned entry. Scheduling and policy checks belong to the caller."""
    if principal.get("subject") != "news-worker:news-ru-production-vm113":
        raise AssetError("ACCESS_DENIED")
    if not isinstance(item.get("receipt_sha256"), str):
        raise AssetError("INPUT_INVALID")
    return store.reclaim_finalized_staging(
        principal, {"upload_id": item["upload_id"], "asset": item["asset"]},
        rss_receipt_sha256=item["receipt_sha256"],
    )
