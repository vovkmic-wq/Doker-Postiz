from datetime import datetime, timedelta, timezone

import pytest

from news_backup_schedule import plan_backup


def test_same_start_on_both_hosts_and_changed_receipt():
    from hashlib import sha256
    import json
    from news_backup_schedule import pinned_plan

    args = options()
    b = json.dumps(
        dict(
            state="verified",
            checkpoint_id="test",
            verified_at=args["backup"].isoformat(),
            components=[dict(byte_length=args["size"])],
        )
    ).encode()
    r = json.dumps(
        dict(
            state="passed",
            checkpoint_id="test",
            isolated=True,
            verified_at=args["restored"].isoformat(),
            backup_receipt_sha256=sha256(b).hexdigest(),
        )
    ).encode()
    pins = dict(
        pins=dict(backup=sha256(b).hexdigest(), restore=sha256(r).hexdigest()),
        issued_at=args["now"].isoformat(),
        expires_at=args["expires"].isoformat(),
    )
    vm = pinned_plan(args["now"], pins, b, r, args["mandate"])
    omv = pinned_plan(vm["start"] + timedelta(minutes=30), pins, b, r, args["mandate"])
    assert vm["start"] == omv["start"] < args["backup"] + timedelta(hours=11)
    assert omv["action"] == "start" and vm["action"] == "wait"
    with pytest.raises(ValueError, match="HASH_MISMATCH"):
        pinned_plan(args["now"], pins, b, r + b" ", args["mandate"])


def options():
    base = datetime(2026, 12, 20, tzinfo=timezone.utc)
    return dict(
        now=base + timedelta(hours=1),
        backup=base,
        restored=base + timedelta(minutes=5),
        expires=base + timedelta(hours=12),
        size=285012504,
        mandate=dict(
            interval_seconds=39600,
            rules=dict(backup_max_age_seconds=86400, restore_max_age_seconds=604800),
        ),
    )


def test_slow_transfer_and_restart():
    args = options()
    initial = plan_backup(**args)
    assert initial["start"] < args["backup"] + timedelta(hours=11)
    args["samples"] = [
        dict(
            bytes=300000000,
            transfer=4200,
            capture=240,
            restore=600,
            importer=400,
            verify=320,
            switch=330,
        )
    ]
    slow = plan_backup(**args)
    assert slow["start"] < initial["start"] < initial["switch_by"]
    assert slow["retry_seconds"] >= 4200 + 320 + 400 + 300
    assert slow["action"] == "wait"
    args["now"] = slow["start"]
    assert plan_backup(**args)["action"] == "start"
    args.update(active=True, received=50000000)
    resumed = plan_backup(**args)
    assert resumed == plan_backup(**args) and resumed["action"] == "continue"
    args["now"] = args["expires"] + timedelta(seconds=1)
    late = plan_backup(**args)
    assert late["warn"] and late["deadline"] == args["expires"] and late["action"] == "continue"


@pytest.mark.parametrize(
    "key,offset", [("backup_max_age_seconds", 0), ("restore_max_age_seconds", 300)]
)
def test_closest_deadline(key, offset):
    args = options()
    args["mandate"]["rules"][key] = 9000
    result = plan_backup(**args)
    assert result["deadline"] == args["backup"] + timedelta(seconds=9000 + offset)
    assert result["warn"] and result["action"] == "start"


def test_nominal_can_be_earlier():
    args = options()
    args["expires"] += timedelta(days=3)
    assert plan_backup(**args)["start"] == args["backup"] + timedelta(hours=11)


@pytest.mark.parametrize(
    "patch",
    [
        dict(size=True),
        dict(rate_floor=0),
        dict(received=-1),
        dict(active=True, received=999999999),
        dict(now=datetime(2026, 1, 1)),
    ],
)
def test_reject_bad_inputs(patch):
    with pytest.raises(ValueError):
        plan_backup(**{**options(), **patch})
