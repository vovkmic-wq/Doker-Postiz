"""Stage one attributable fictional historical quote in the isolated finance acceptance run."""

import hashlib
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy.engine import make_url

from artifact_raw_adapter import C05RawAssetAdapter
from artifact_store import VolumeAssetStore
from finance_batch import batch_digest
from finance_ingest_runner import run
from soak_feed import SOURCE_ORIGIN, TERMS_SHA256


def stage_batch(state, instance, epoch):
    dsn = (state / "facts.dsn").read_text().strip()
    database = make_url(dsn)
    if database.get_backend_name() != "postgresql" or not (database.database or "").endswith(("_fixture", "_test")):
        raise ValueError("SOAK_DATABASE_NOT_DISPOSABLE")
    checked = datetime.fromtimestamp(epoch, timezone.utc)
    observed = checked - timedelta(days=2)
    quote = {"period": observed.date().isoformat(), "instrument": "SYNTH-A", "venue": "fixture",
             "metric": "official_reference_rate", "unit": "currency_per_unit", "currency": "SYN",
             "value": "12.50", "market_time": observed.isoformat()}
    original = json.dumps(quote, ensure_ascii=False, sort_keys=True).encode()
    writer = C05RawAssetAdapter(VolumeAssetStore(state / instance), principal={
        "subject": instance, "read_scopes": ["source"], "write_scopes": ["source"]})
    raw = writer.put(original, expected_sha256=hashlib.sha256(original).hexdigest())
    archive = {"publisher": "Synthetic archive", "source_id": "feed-00",
               "url": SOURCE_ORIGIN + "/finance/archive/" + observed.date().isoformat(),
               "content_sha256": raw["sha256"], "rights_status": "verified",
               "rights_evidence_sha256": TERMS_SHA256}
    fact = {**quote, "fact_id": "historical-a", "availability": "historical",
            "observed_at": observed.isoformat(), "received_at": observed.isoformat(), "source": archive}
    batch = {"version": "finance-fact-batch-v1", "instance_id": instance, "checked_at": checked.isoformat(),
             "ttl_seconds": 3600, "facts": [fact]}
    batch["batch_sha256"] = batch_digest(batch)
    directory = state / "batches"
    directory.mkdir(mode=0o700)
    path = directory / "00.json"
    with path.open("x", encoding="utf-8") as stream:
        json.dump(batch, stream)
    with (directory / "source-receipt.json").open("x", encoding="utf-8") as stream:
        json.dump(raw, stream)
    receipt = run(path, dsn=dsn)
    if receipt["counts"] != {"inserted": 1, "conflict": 0, "duplicate": 0}:
        raise ValueError("SOAK_FINANCE_FIXTURE_FACT_MISSING")
    return batch["batch_sha256"]
