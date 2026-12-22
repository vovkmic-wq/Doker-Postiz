"""Hand off already approved NEWS dispatches independently. Never creates approvals."""

import hashlib
import json
import math
import os
import re
import subprocess
import uuid

QUERY = """
SELECT t.platform,d.id,t.binding_hash,d.snapshot_hash,d.due_at,
       v.draft_id,v.revision,v.source_revision
FROM hub_dispatches d JOIN hub_variants v ON d.variant_id=v.id
JOIN hub_targets t ON v.target_id=t.id
JOIN hub_approvals a ON d.approval_id=a.id AND a.variant_id=v.id
WHERE d.state='pending' AND d.attempts=0 AND d.lease_until=0
 AND d.owner IS NULL AND d.error IS NULL AND d.external_id IS NULL
 AND d.permalink IS NULL AND NOT d.verified
 AND d.due_at<=@now AND d.due_at>@now-600
 AND v.state='approved' AND v.binding_hash=t.binding_hash AND v.revision=d.revision
 AND NOT a.revoked AND a.actor='owner' AND a.revision=v.revision
 AND a.scheduled_at=d.due_at AND a.snapshot_hash=d.snapshot_hash
 AND t.id='spb_news_' || t.platform AND t.enabled AND NOT t.paused
 AND EXISTS (SELECT 1 FROM editorial_control WHERE id='main' AND NOT paused)
 AND NOT EXISTS (SELECT 1 FROM hub_dispatch_attempts WHERE dispatch_id=d.id)
 AND NOT EXISTS (SELECT 1 FROM hub_dispatches x JOIN hub_variants y ON x.variant_id=y.id
                 WHERE y.target_id=t.id AND x.state IN ('sending','unknown'))
 AND NOT EXISTS (SELECT 1 FROM hub_bridge_posts WHERE mutation_owner<>'' OR mutation_until>0)
ORDER BY d.due_at,CASE WHEN t.platform='telegram' THEN 0 ELSE 1 END,d.id
"""


def submit(rows, pins, directory, launch):
    results = []
    seen = set()
    for row in rows:
        try:
            role, ident, binding, snapshot, due, draft, revision, source = row
            if (
                role not in ("max", "telegram")
                or binding != pins[role]
                or not re.fullmatch("[a-f0-9]{64}", binding)
                or not re.fullmatch("[a-f0-9]{64}", snapshot)
                or not math.isfinite(due)
                or any(str(uuid.UUID(x)) != x for x in (draft, ident))
                or any(type(i) is not int or i <= 0 for i in (revision, source))
            ):
                raise ValueError("invalid binding")
            # Keep later jobs eligible for the next poll, even if the first
            # descriptor is still waiting for its sender or reconciliation.
            if role in seen:
                results.append("deferred")
                continue
            seen.add(role)
            data = json.dumps(list(row), separators=(",", ":")).encode()
            key = hashlib.sha256(data).hexdigest()
            try:
                fd = os.open(
                    directory / (key + ".json"), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
                )
            except FileExistsError:
                results.append("reconcile")
                continue
            with os.fdopen(fd, "wb") as out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            launch(key)
            results.append("submitted")
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
            results.append("reconcile")
    return results


def _sync_directory(directory):
    parent = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


def scheduled(pins, directory, read):
    if (
        directory.resolve() != directory
        or directory.stat().st_uid
        or directory.stat().st_mode & 0o077
    ):
        raise PermissionError("dispatch directory")
    sql = QUERY.replace("@now", "extract(epoch from now())")
    rows = json.loads(
        read(
            "select coalesce(json_agg(row_to_json(jobs)), '[]') from (@query) jobs".replace(
                "@query", sql
            )
        )
    )
    order = (
        "platform",
        "id",
        "binding_hash",
        "snapshot_hash",
        "due_at",
        "draft_id",
        "revision",
        "source_revision",
    )
    rows = [[job.get(k) for k in order] for job in rows]

    def launch(key):
        _sync_directory(directory)
        subprocess.run(
            ["systemctl", "start", "--no-block", "news113-dispatch@" + key + ".service"],
            timeout=40,
            check=True,
        )

    return submit(rows, pins, directory, launch)
