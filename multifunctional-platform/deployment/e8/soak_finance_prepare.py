"""Prepare a separate historical finance bulletin against a bounded synthetic permit."""

import argparse
from contextlib import ExitStack
from importlib.metadata import version
import json
from pathlib import Path
import re
import sys

import psycopg
from max_postiz_agent.collectors import Item, detect_language
from news_store import read_event_digest
from registry import get_current_profile
from soak_dispatch import open_fixture_hub
from soak_feed import HOURS, SOURCE_ORIGIN, TERMS_SHA256, identity
from soak_finance_projection import project
from soak_inbox import FixtureMAX, FixtureTelegram
from soak_native_prepare import prepare_item, utc_start
from soak_profile_evidence import digest


def prepare_finance(hub, control, events, facts, *, permit, start, hour, batch_path, journal):
    databases = [conn.info.dbname for conn in (control, events, facts)] + [hub.db.engine.url.database]
    if (version("max-postiz-agent") != "0.15.28" or hub.db.engine.dialect.name != "postgresql"
            or len(set(databases)) != 4 or any(not name.endswith(("_fixture", "_test")) for name in databases)
            or not isinstance(hub.publisher, FixtureMAX)
            or not isinstance(hub.routes.injected.get("telegram"), FixtureTelegram)
            or hub.settings.channel("main")["publication"]["mode"] != "review"):
        raise ValueError("SOAK_FINANCE_ISOLATION_REQUIRED")
    if (set(permit) != {"scope", "instance", "revision", "start", "hours", "batch_sha256"}
            or permit["scope"] != "synthetic-finance-prepare" or type(permit["hours"]) is not int
            or type(hour) is not int or not 0 <= hour < permit["hours"] <= HOURS or permit["start"] != start
            or not isinstance(permit["batch_sha256"], dict)):
        raise ValueError("SOAK_FINANCE_PERMIT_INVALID")
    instance, revision, epoch = permit["instance"], permit["revision"], start + hour * 3600
    record = get_current_profile(control, instance)
    if not record or record["revision"] != revision:
        raise ValueError("SOAK_FINANCE_PROFILE_REVISION_MISMATCH")
    selected = [row for row in read_event_digest(events, record)["events"]
                if row["event_time"] == epoch and row["decision"] == "new_event"]
    if not selected:
        raise ValueError("SOAK_FINANCE_EXACT_INPUT_REQUIRED")
    observed = min(selected, key=lambda row: row["observation_id"])["observation_id"]
    event, source, body, proof, batch_sha = project(record, events, facts, batch_path=batch_path,
        instance=instance, observation_id=observed, epoch=epoch)
    token = event["url"].removeprefix(SOURCE_ORIGIN + "/materials/")
    match = re.fullmatch(r"soak-finance-(\d{2})-(\d{2})-([0-9])", token)
    if (not match or event["url"] != SOURCE_ORIGIN + "/materials/" + token or int(match[1]) != hour
            or token != identity("finance",hour,int(match[2]),int(match[3]))
            or event["source_id"] != "feed-" + match[2] or batch_sha != permit["batch_sha256"].get(str(hour))):
        raise ValueError("SOAK_FINANCE_AUTHORIZATION_MISMATCH")
    legacy = hub.settings.source(source["source_id"])
    if (source["url"] != SOURCE_ORIGIN + "/finance/replay/" + match[2] or legacy["endpoint"] != source["url"]
            or legacy["channel_ids"] != ["main"] or not legacy["enabled"] or not legacy["rights"]["verified"]
            or not legacy["rights"]["allow_storage"] or not legacy["rights"]["allow_derivative"]
            or source["rights"]["license_terms_sha256"] != TERMS_SHA256
            or legacy["rights"]["evidence_ref"] != "sha256:" + TERMS_SHA256):
        raise ValueError("SOAK_FINANCE_SOURCE_BINDING_MISMATCH")
    item = Item(token,event["title"],body,event["url"],epoch,detect_language(body))
    return prepare_item(hub,item=item,source_id=source["source_id"],profile="finance",instance=instance,
                        revision=revision,observation_id=observed,expected_evidence=digest(proof),hour=hour,journal=journal)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("root","dsn-file","inbox-dir","control-dsn-file","events-dsn-file","facts-dsn-file","batch-dir",
                  "permit-file","journal"):
        parser.add_argument("--"+field, type=Path, required=True)
    parser.add_argument("--hour",type=int,required=True,choices=range(HOURS))
    parser.add_argument("--start",type=utc_start,required=True)
    parser.add_argument("--pinned-models",action="store_true")
    args = parser.parse_args()
    try:
        with ExitStack() as stack:
            dbs = [stack.enter_context(psycopg.connect(path.read_text().strip(),connect_timeout=5,
                                               options="-c default_transaction_read_only=on -c statement_timeout=15000"))
                   for path in (args.control_dsn_file,args.events_dsn_file,args.facts_dsn_file)]
            from news_model_editor import NewsModelEditor
            hub,_ = stack.enter_context(open_fixture_hub(args.root,args.dsn_file,args.inbox_dir,
                                         editor_factory=NewsModelEditor if args.pinned_models else None))
            receipt = prepare_finance(hub,*dbs,permit=json.loads(args.permit_file.read_bytes()),
                start=args.start,hour=args.hour,
                batch_path=args.batch_dir / f"{args.hour:02}.json",journal=args.journal)
        print(json.dumps(receipt,sort_keys=True))
        return 0 if receipt["state"] == "ready" else 2
    except Exception as exc:
        code = getattr(exc,"code",None)
        if not isinstance(code,str) and isinstance(exc,ValueError) and str(exc).startswith("SOAK_"):
            code = str(exc)
        if not isinstance(code,str) or re.fullmatch("[A-Z0-9_]{1,96}",code) is None:
            code = "SOAK_FINANCE_PREPARATION_FAILED"
        print(json.dumps({"state":"blocked","code":code}),file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
