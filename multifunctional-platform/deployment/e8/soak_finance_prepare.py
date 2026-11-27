"""Prepare a separate historical finance bulletin against a bounded synthetic permit."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time

from max_postiz_agent.collectors import Item, detect_language
from registry import get_current_profile
from soak_feed import HOURS, SOURCE_ORIGIN, TERMS_SHA256, identity
from soak_finance_projection import project
from soak_native_prepare import prepare_item, require_isolation, scoped_stores, utc_start
from soak_profile_evidence import digest


def prepare_finance(hub, control, events, facts, *, permit, start, hour, batch_path, journal):
    require_isolation(hub, (control,events,facts))
    if (set(permit) != {"scope", "instance", "revision", "start", "hours", "batch_sha256"}
            or permit["scope"] != "synthetic-finance-prepare" or type(permit["hours"]) is not int
            or type(hour) is not int or not 0 <= hour < permit["hours"] <= HOURS or permit["start"] != start
            or not isinstance(permit["batch_sha256"], dict)):
        raise ValueError("SOAK_FINANCE_PERMIT_INVALID")
    instance, revision, epoch = permit["instance"], permit["revision"], start + hour * 3600
    if not epoch <= time.time() < epoch + 3600:
        raise ValueError("SOAK_FINANCE_HOUR_NOT_CURRENT")
    record = get_current_profile(control, instance)
    if not record or record["revision"] != revision:
        raise ValueError("SOAK_FINANCE_PROFILE_REVISION_MISMATCH")
    # Resolve the fixture source by its stable feed identity even under 1,000 arrivals/hour.
    # project() independently enforces current cluster, freshness, rights and exact observation.
    external = identity("finance", hour, 0, 0)
    with events.transaction():
        selected = events.execute(
            "SELECT observation_id FROM editorial_news.observations WHERE instance_id=%s "
            "AND source_id='feed-00' AND external_id=%s AND canonical_url=%s AND published_at=%s "
            "AND decision='new_event' AND gate_accepted AND gate_requested_use='summary'",
            (instance, external, SOURCE_ORIGIN + "/materials/" + external, epoch),
        ).fetchall()
    if len(selected) != 1:
        raise ValueError("SOAK_FINANCE_EXACT_INPUT_REQUIRED")
    observed = selected[0][0]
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
        paths = (args.control_dsn_file,args.events_dsn_file,args.facts_dsn_file)
        with scoped_stores(args,paths,profile="finance") as (hub,dbs):
            receipt = prepare_finance(hub,*dbs,permit=json.loads(args.permit_file.read_bytes()),
                start=args.start,hour=args.hour,
                batch_path=args.batch_dir / f"{args.hour:02}.json",journal=args.journal)
        if receipt["state"] == "ready":
            from soak_verify_finance import verify
            replay_args = argparse.Namespace(
                start=datetime.fromtimestamp(args.start, timezone.utc).isoformat(), hour=args.hour,
                settings_root=args.root, hub_dsn_file=args.dsn_file, control_dsn_file=args.control_dsn_file,
                events_dsn_file=args.events_dsn_file, facts_dsn_file=args.facts_dsn_file,
                batch_file=args.batch_dir / f"{args.hour:02}.json", instance=receipt["instance_id"],
                profile_revision=receipt["profile_revision"], observation_id=receipt["observation_id"],
                draft_id=receipt["draft_id"],
            )
            if any(receipt.get(key) != value for key, value in verify(replay_args).items()):
                raise ValueError("SOAK_FINANCE_PREPARATION_REPLAY_MISMATCH")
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
