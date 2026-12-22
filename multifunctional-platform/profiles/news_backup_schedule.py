"""Compute a start time only. Never grant storage access or extend a receipt."""

from datetime import datetime, timedelta
from hashlib import sha256
import json


def pinned_plan(now, pins, backup_bytes, restore_bytes, mandate):
    """Same signed predecessor and calibration on both hosts. Caller authenticates pins."""
    for name, raw in (("backup", backup_bytes), ("restore", restore_bytes)):
        if sha256(raw).hexdigest() != pins["pins"][name]:
            raise ValueError("NEWS_BACKUP_HASH_MISMATCH")
    b, r = json.loads(backup_bytes), json.loads(restore_bytes)
    if (
        r["backup_receipt_sha256"] != pins["pins"]["backup"]
        or r["checkpoint_id"] != b["checkpoint_id"]
        or r["state"] != "passed"
        or r["isolated"] is not True
        or b["state"] != "verified"
    ):
        raise ValueError("NEWS_BACKUP_PAIR_INVALID")
    backup = datetime.fromisoformat(b["verified_at"].replace("Z", "+00:00"))
    restored = datetime.fromisoformat(r["verified_at"].replace("Z", "+00:00"))
    issued = datetime.fromisoformat(pins["issued_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(pins["expires_at"].replace("Z", "+00:00"))
    if not restored <= issued < expires:
        raise ValueError("NEWS_BACKUP_CLOCK_INVALID")
    size = sum(_positive(x["byte_length"]) for x in b["components"])
    # Include the observed handoff to the signer, not just network throughput.
    # Budget the entire measured interval as a conservative transfer estimate.
    elapsed = max(1, int((issued - restored).total_seconds()) + 1)
    sample = dict(
        bytes=size,
        transfer=elapsed,
        capture=180,
        importer=300,
        restore=max(1, int((restored - backup).total_seconds()) + 1),
        verify=300,
        switch=300,
    )
    return plan_backup(
        now=now,
        backup=backup,
        restored=restored,
        expires=expires,
        mandate=mandate,
        size=size,
        samples=[sample],
    )


def _positive(value):
    if type(value) is not int or value < 1:
        raise ValueError("NEWS_BACKUP_BUDGET_INVALID")
    return value


def _ceil(n, d):
    return (n + d - 1) // d


def plan_backup(
    *,
    now,
    backup,
    restored,
    expires,
    mandate,
    size,
    samples=(),
    active=False,
    received=0,
    rate_floor=100_000,
    timer=300,
    capture=180,
    importer=300,
    restore=480,
    verify=300,
    switch=300,
):
    """Use verified UTC instants and completed transfers, never local file mtimes.

    Stage durations are seconds. The configured conservative throughput is an
    upper bound on the rate used for budgeting. A slower observation wins.
    """
    if (
        any(
            not isinstance(t, datetime) or t.utcoffset() is None
            for t in (now, backup, restored, expires)
        )
        or not backup <= restored <= now
    ):
        raise ValueError("NEWS_BACKUP_CLOCK_INVALID")
    if (
        type(active) is not bool
        or type(received) is not int
        or not 0 <= received <= _positive(size)
        or (not active and received)
    ):
        raise ValueError("NEWS_BACKUP_PROGRESS_INVALID")
    for value in (rate_floor, timer, capture, importer, restore, verify, switch):
        _positive(value)
    rules = mandate["rules"]
    deadline = min(
        expires,
        backup + timedelta(seconds=_positive(rules["backup_max_age_seconds"])),
        restored + timedelta(seconds=_positive(rules["restore_max_age_seconds"])),
    )
    nominal = backup + timedelta(seconds=_positive(mandate["interval_seconds"]))
    speed = rate_floor
    for sample in samples:
        length = _positive(sample["bytes"])
        speed = min(speed, max(1, length // _positive(sample["transfer"])))
        size = max(size, length)
        capture = max(capture, _positive(sample["capture"]))
        restore = max(restore, _positive(sample["restore"]))
        importer = max(importer, _positive(sample["importer"]))
        verify = max(verify, _positive(sample["verify"]))
        switch = max(switch, _positive(sample["switch"]))
    # Reserve 25% growth and a full transfer + verification retry.
    projected = _ceil(size * 5, 4)
    transfer = _ceil(projected, speed)
    retry = timer + importer + transfer + verify
    budget = timer + capture + restore + importer + transfer + verify + switch + retry
    start = min(nominal, deadline - timedelta(seconds=budget))
    remaining = (
        timer + _ceil(projected - received, speed) + verify + switch + retry if active else budget
    )
    slack = (deadline - now).total_seconds() - remaining
    return dict(
        deadline=deadline,
        start=start,
        switch_by=deadline - timedelta(seconds=retry),
        budget_seconds=budget,
        retry_seconds=retry,
        projected_bytes=projected,
        rate_bytes_per_second=speed,
        slack_seconds=slack,
        warn=slack <= timer,
        action="continue" if active else "start" if now >= start else "wait",
    )
