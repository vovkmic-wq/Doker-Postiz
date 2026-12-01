"""Stage one attributable fictional historical quote in the isolated finance acceptance run."""

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from secrets import token_hex
from tempfile import NamedTemporaryFile, TemporaryDirectory
import time
from datetime import datetime, timedelta, timezone

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

from artifact_raw_adapter import C05RawAssetAdapter
from artifact_store import VolumeAssetStore
from finance_batch import batch_digest
from finance_ingest_runner import run
from finance_source_policy import canonical_policy_bytes, policy_sha256
from finance_store import initialize, provision_runtime_roles, reader_role, writer_role
from seed_news_storage_admission import seed as seed_storage
from unittest.mock import patch
from soak_feed import HOURS, SOURCE_ORIGIN, TERMS_SHA256


def fixture_database(dsn):
    database = make_url(dsn)
    if (os.getenv("E8_SYNTHETIC_TRANSPORT") != "1"
            or database.get_backend_name() != "postgresql"
            or database.host not in {"127.0.0.1", "localhost", "::1"}
            or database.query
            or not (database.database or "").endswith(("_fixture", "_test"))):
        raise ValueError("SOAK_DATABASE_NOT_DISPOSABLE")
    return database


def provision_fixture_facts(state, instance, admin_dsn):
    """Provision separate, least-privilege endpoints in a fresh fixture database."""
    database = fixture_database(admin_dsn)
    roles = ((writer_role(instance), "facts-writer.dsn"), (reader_role(instance), "facts.dsn"))
    credentials = [(role, filename, token_hex(32)) for role, filename in roles]
    with psycopg.connect(admin_dsn) as admin:
        for role, _, password in credentials:
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(password),
            ))
        initialize(admin, instance_id=instance)
        provision_runtime_roles(admin, instance_id=instance)
    for role, filename, password in credentials:
        endpoint = state / filename
        url = database.set(username=role, password=password)
        descriptor = os.open(endpoint, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(url.render_as_string(hide_password=False))
            stream.flush()
            os.fsync(stream.fileno())


def planned_source_policy(instance):
    """Return a source allowlist used only by the synthetic disposable fixture."""
    return {
        "schema_version": "finance-source-policy-v1",
        "policy_id": "e8-synthetic-finance-policy",
        "revision": 1,
        "instance_id": instance,
        "state": "enabled",
        "sources": [{
            "source_id": "feed-00", "publisher": "Synthetic archive",
            "url_template": SOURCE_ORIGIN + "/finance/archive/{period}",
            "rights_evidence_sha256": TERMS_SHA256,
            "metrics": ["official_reference_rate"], "instruments": ["SYNTH-A"],
            "currencies": ["SYN"], "availabilities": ["historical"],
        }],
    }


def planned_batch(instance, start, hour):
    """Construct one synthetic input without recording an observation or a completed hour."""
    if not isinstance(instance, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", instance):
        raise ValueError("SOAK_FINANCE_INSTANCE_MISMATCH")
    if type(hour) is not int or not 0 <= hour < HOURS:
        raise ValueError("SOAK_FINANCE_HOUR_INVALID")
    checked = datetime.fromtimestamp(start + hour * 3600, timezone.utc)
    observed = checked - timedelta(days=2 + hour)
    quote = {"period": observed.date().isoformat(), "instrument": "SYNTH-A", "venue": "fixture",
             "metric": "official_reference_rate", "unit": "currency_per_unit", "currency": "SYN",
             "value": "12.50", "market_time": observed.isoformat()}
    original = json.dumps(quote, ensure_ascii=False, sort_keys=True).encode()
    archive = {"publisher": "Synthetic archive", "source_id": "feed-00",
               "url": SOURCE_ORIGIN + "/finance/archive/" + observed.date().isoformat(),
               "content_sha256": hashlib.sha256(original).hexdigest(), "rights_status": "verified",
               "rights_evidence_sha256": TERMS_SHA256}
    fact = {**quote, "fact_id": f"historical-{hour:02}", "availability": "historical",
            "observed_at": observed.isoformat(), "received_at": observed.isoformat(), "source": archive}
    source_policy = planned_source_policy(instance)
    batch = {"version": "finance-fact-batch-v2", "instance_id": instance,
             "checked_at": checked.isoformat(), "ttl_seconds": 3600, "facts": [fact],
             "source_policy": {"policy_id": source_policy["policy_id"],
                               "revision": source_policy["revision"],
                               "policy_sha256": policy_sha256(source_policy)}}
    batch["batch_sha256"] = batch_digest(batch)
    return original, batch


def persist_exact(path, value):
    """Publish a complete file once, accepting only identical content after interruption."""
    payload = json.dumps(value, sort_keys=True).encode()
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        try:
            os.link(temp, path)
        except FileExistsError:
            if path.read_bytes() != payload:
                raise ValueError("SOAK_FINANCE_STAGED_CONTENT_MISMATCH") from None
    finally:
        temp.unlink(missing_ok=True)


def stage_batch(state, instance, epoch, hour=0):
    original, batch = planned_batch(instance, epoch, hour)
    now = time.time()
    if not epoch + hour * 3600 <= now < epoch + (hour + 1) * 3600:
        raise ValueError("SOAK_FINANCE_HOUR_NOT_CURRENT")
    if os.getenv("EDITORIAL_INSTANCE_ID") != instance:
        raise ValueError("SOAK_FINANCE_INSTANCE_MISMATCH")
    dsn = (state / "facts-writer.dsn").read_text(encoding="utf-8").strip()
    if fixture_database(dsn).username != writer_role(instance):
        raise ValueError("SOAK_FINANCE_WRITER_ROLE_MISMATCH")
    writer = C05RawAssetAdapter(VolumeAssetStore(state / instance), principal={
        "subject": instance, "read_scopes": ["source"], "write_scopes": ["source"]})
    raw = writer.put(original, expected_sha256=hashlib.sha256(original).hexdigest())
    directory = state / "batches"
    directory.mkdir(mode=0o700, exist_ok=True)
    path = directory / f"{hour:02}.json"
    persist_exact(directory / ("source-" + raw["sha256"] + ".json"), raw)
    persist_exact(path, batch)
    source_policy = planned_source_policy(instance)
    policy_bytes = canonical_policy_bytes(source_policy)
    policy_path = state / "finance-source-policy.json"
    persist_exact(policy_path, source_policy)
    with TemporaryDirectory(prefix="finance-admission-", dir=state) as admission:
        seed_storage(Path(admission), instance, profile="finance")
        with patch.dict(os.environ, {
            "EDITORIAL_FINANCE_SOURCE_POLICY_FILE": str(policy_path),
            "EDITORIAL_FINANCE_SOURCE_POLICY_SHA256": hashlib.sha256(policy_bytes).hexdigest(),
            "EDITORIAL_STORAGE_ADMISSION_MODE": "synthetic_test",
            "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": admission,
        }):
            receipt = run(path, dsn=dsn)
    if receipt["counts"] not in ({"inserted": 1, "conflict": 0, "duplicate": 0},
                                  {"inserted": 0, "conflict": 0, "duplicate": 1}):
        raise ValueError("SOAK_FINANCE_FIXTURE_FACT_MISSING")
    return batch["batch_sha256"]


def stage_permitted_hour(state, instance, start, hour):
    permit = json.loads((state / "permit.json").read_bytes())
    _, batch = planned_batch(instance, start, hour)
    if (permit.get("scope") != "synthetic-finance-prepare" or permit.get("instance") != instance
            or permit.get("start") != start or type(permit.get("hours")) is not int
            or not 0 <= hour < permit["hours"] <= HOURS
            or permit.get("batch_sha256", {}).get(str(hour)) != batch["batch_sha256"]):
        raise ValueError("SOAK_FINANCE_AUTHORIZATION_MISMATCH")
    digest = stage_batch(state, instance, start, hour)
    return {"profile": "finance", "instance_id": instance, "hour": hour, "batch_sha256": digest}


if __name__ == "__main__":
    from soak_native_prepare import utc_start

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--start", required=True, type=utc_start)
    parser.add_argument("--hour", required=True, type=int, choices=range(HOURS))
    args = parser.parse_args()
    print(json.dumps(stage_permitted_hour(args.state, args.instance, args.start, args.hour)))
