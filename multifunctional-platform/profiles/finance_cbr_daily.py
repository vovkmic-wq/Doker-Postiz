"""Convert a captured CBR daily XML response into a pinned historical batch."""

import argparse
from datetime import datetime, time
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from xml.parsers import expat
from zoneinfo import ZoneInfo

from finance_batch import batch_digest, validate_batch
from finance_source_policy import validate_facts_against_policy, validate_source_policy


SOURCE_ID = "cbr-official-fx"
SOURCE_URL = "https://www.cbr.ru/scripts/XML_daily.asp"
PUBLISHER = "Банк России"
METRIC = "official_fx_rate"
MAX_XML_BYTES = 128 * 1024
_CODE = re.compile(r"[A-Z]{3}")
_RATE = re.compile(r"[0-9]{1,12}(?:,[0-9]{1,12})?(?:E[+-][0-9]{1,2})?")
_DATE = re.compile(r"[0-9]{2}\.[0-9]{2}\.[0-9]{4}")


def _reject_doctype(*_):
    raise ValueError("FINANCE_CBR_XML_INVALID")


def build_batch(
    payload: bytes,
    *,
    instance_id: str,
    source_policy: dict,
    source_policy_sha256: str,
    observed_at: datetime,
    received_at: datetime,
) -> dict:
    """Keep the published per-unit rate and effective date, with an approved source pin."""
    policy = validate_source_policy(
        source_policy, instance_id=instance_id, expected_sha256=source_policy_sha256,
    )
    source = next((s for s in policy["sources"] if s["source_id"] == SOURCE_ID), None)
    if source is None or policy["state"] != "enabled":
        raise ValueError("FINANCE_CBR_SOURCE_NOT_ENABLED")
    if source["url_template"] != SOURCE_URL or source["publisher"] != PUBLISHER:
        raise ValueError("FINANCE_CBR_SOURCE_POLICY_MISMATCH")
    if (not isinstance(payload, bytes) or not 1 <= len(payload) <= MAX_XML_BYTES
            or b"\0" in payload or b"<!DOCTYPE" in payload.upper() or b"<!ENTITY" in payload.upper()):
        raise ValueError("FINANCE_CBR_XML_INVALID")
    try:
        tree = ET.TreeBuilder()
        parser = expat.ParserCreate()
        parser.StartDoctypeDeclHandler = _reject_doctype
        parser.StartElementHandler = tree.start
        parser.EndElementHandler = tree.end
        parser.CharacterDataHandler = tree.data
        parser.Parse(payload, True)
        xml = tree.close()
        date_text = xml.attrib.get("Date", "")
        if xml.tag != "ValCurs" or not _DATE.fullmatch(date_text):
            raise ValueError
        effective_date = datetime.strptime(date_text, "%d.%m.%Y").date()
    except (expat.ExpatError, ValueError, LookupError):
        raise ValueError("FINANCE_CBR_XML_INVALID") from None
    effective_at = datetime.combine(effective_date, time.min, tzinfo=ZoneInfo("Europe/Moscow"))
    xml_sha256 = hashlib.sha256(payload).hexdigest()
    facts = []
    seen = set()
    for row in xml:
        codes = row.findall("CharCode")
        rates = row.findall("VunitRate")
        if row.tag != "Valute" or len(codes) != 1 or len(rates) != 1:
            raise ValueError("FINANCE_CBR_XML_INVALID")
        code = codes[0].text or ""
        rate = rates[0].text or ""
        if (len(codes[0]) or len(rates[0]) or not _CODE.fullmatch(code)
                or not _RATE.fullmatch(rate) or code in seen):
            raise ValueError("FINANCE_CBR_XML_INVALID")
        decimal = Decimal(rate.replace(",", "."))
        if decimal <= 0:
            raise ValueError("FINANCE_CBR_XML_INVALID")
        seen.add(code)
        instrument = f"{code}/RUB"
        if instrument not in source["instruments"]:
            continue
        date = effective_date.isoformat()
        value = format(decimal.normalize(), "f")
        fact_key = hashlib.sha256(f"{SOURCE_ID}:{date}:{instrument}:{value}".encode()).hexdigest()
        facts.append({
            "fact_id": "cbr-" + fact_key,
            "metric": METRIC,
            "instrument": instrument,
            "unit": f"RUB per {code}",
            "currency": "RUB",
            "venue": SOURCE_ID,
            "period": date,
            "value": value,
            "market_time": effective_at.isoformat(),
            "observed_at": observed_at.isoformat(),
            "received_at": received_at.isoformat(),
            "availability": "historical",
            "source": {
                "publisher": PUBLISHER,
                "source_id": SOURCE_ID,
                "url": SOURCE_URL,
                "content_sha256": xml_sha256,
                "rights_status": "verified",
                "rights_evidence_sha256": source["rights_evidence_sha256"],
            },
        })
    batch = {
        "version": "finance-fact-batch-v2",
        "instance_id": instance_id,
        "checked_at": received_at.isoformat(),
        "ttl_seconds": 0,
        "source_policy": {key: policy[key] for key in ("policy_id", "revision", "policy_sha256")},
        "facts": sorted(facts, key=lambda fact: fact["instrument"]),
    }
    batch["batch_sha256"] = batch_digest(batch)
    checked = validate_batch(batch)
    validate_facts_against_policy(checked["facts"], policy)
    return batch


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml", type=Path, required=True)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--policy-sha256", required=True)
    parser.add_argument("--observed-at", type=datetime.fromisoformat, required=True)
    parser.add_argument("--received-at", type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    try:
        with args.xml.open("rb") as stream:
            data = stream.read(MAX_XML_BYTES + 1)
        with args.policy.open("rb") as stream:
            policy = stream.read(MAX_XML_BYTES + 1)
        if len(policy) > MAX_XML_BYTES:
            raise ValueError
        batch = build_batch(
            data, instance_id=args.instance, source_policy=json.loads(policy),
            source_policy_sha256=args.policy_sha256, observed_at=args.observed_at,
            received_at=args.received_at,
        )
    except (OSError, ValueError):
        parser.exit(2, "FINANCE_CBR_BATCH_REJECTED\n")
    print(json.dumps(batch))


if __name__ == "__main__":
    main()
