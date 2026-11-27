"""Prepare one licensed and independently reviewed synthetic recipe through the native Hub."""

import argparse
import json
from pathlib import Path
import re
import sys

from max_postiz_agent.collectors import Item
from registry import get_current_profile
from soak_c05_reader import open_store
from soak_feed import HOURS, SOURCE_ORIGIN, TERMS_SHA256
from soak_native_prepare import prepare_item, require_isolation, scoped_stores, utc_start
from soak_profile_evidence import digest
from soak_recipe_projection import project_recipe, render


def prepare_recipe(hub, control, events, state, store, *, permit, start, hour, candidate_path, journal):
    require_isolation(hub, (control,events,state))
    if (set(permit) != {"scope","instance","revision","start","hours","items"} or permit["scope"] != "synthetic-recipes-prepare"
            or permit["start"] != start or type(hour) is not int or type(permit["hours"]) is not int
            or not 0 <= hour < permit["hours"] <= HOURS or not isinstance(permit["items"],dict)):
        raise ValueError("SOAK_RECIPE_PERMIT_INVALID")
    selected = permit["items"].get(str(hour))
    if (not isinstance(selected,dict) or set(selected) != {"workflow_id","observation_id","candidate_sha256"}
            or not re.fullmatch("[a-f0-9]{64}",selected["candidate_sha256"])):
        raise ValueError("SOAK_RECIPE_PIN_INVALID")
    instance, revision, epoch = permit["instance"], permit["revision"], start + hour * 3600
    record = get_current_profile(control,instance)
    if not record or record["revision"] != revision:
        raise ValueError("SOAK_RECIPE_PROFILE_REVISION_MISMATCH")
    recipe, source, token, published, proof = project_recipe(state,events,store,record,instance=instance,epoch=epoch,
        observation_id=selected["observation_id"],workflow_id=selected["workflow_id"],candidate_path=candidate_path)
    match = re.fullmatch(r"soak-recipes-(\d{2})-(\d{2})-([0-9])",token)
    legacy = hub.settings.source(source["source_id"])
    if (published != epoch or proof["candidate"] != selected["candidate_sha256"] or not match or int(match[1]) != hour
            or source["source_id"] != "feed-" + match[2] or source["url"] != SOURCE_ORIGIN + "/recipes/replay/" + match[2]
            or recipe["source"]["url"] != SOURCE_ORIGIN + "/materials/" + token or source["url"] != legacy["endpoint"]
            or legacy["channel_ids"] != ["main"] or not legacy["enabled"] or not legacy["rights"]["verified"]
            or not legacy["rights"]["allow_storage"] or not legacy["rights"]["allow_derivative"]
            or legacy["rights"]["evidence_ref"] != "sha256:" + TERMS_SHA256):
        raise ValueError("SOAK_RECIPE_AUTHORIZATION_MISMATCH")
    item = Item(token,recipe["title"],render(recipe),recipe["source"]["url"],published,"ru")
    receipt = prepare_item(hub,item=item,source_id=source["source_id"],profile="recipes",instance=instance,
                           revision=revision,observation_id=selected["observation_id"],expected_evidence=digest(proof),
                           hour=hour,journal=journal)
    return {**receipt,"workflow_id":selected["workflow_id"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("root","dsn-file","inbox-dir","control-dsn-file","events-dsn-file","state-dsn-file",
                  "candidate-dir","token-file","permit-file","journal"):
        parser.add_argument("--"+field,type=Path,required=True)
    parser.add_argument("--hour",type=int,required=True,choices=range(HOURS))
    parser.add_argument("--start",type=utc_start,required=True)
    parser.add_argument("--pinned-models",action="store_true")
    args = parser.parse_args()
    try:
        paths = (args.control_dsn_file,args.events_dsn_file,args.state_dsn_file)
        with scoped_stores(args,paths,profile="recipes") as (hub,dbs), open_store(args.token_file) as asset_store:
            receipt = prepare_recipe(hub,*dbs,asset_store,permit=json.loads(args.permit_file.read_bytes()),start=args.start,
                hour=args.hour,candidate_path=args.candidate_dir/f"{args.hour:02}.json",journal=args.journal)
        print(json.dumps(receipt,sort_keys=True))
        return 0 if receipt["state"] == "ready" else 2
    except Exception as exc:
        code = getattr(exc,"code",None)
        if not isinstance(code,str) and isinstance(exc,ValueError) and str(exc).startswith("SOAK_"):
            code = str(exc)
        if not isinstance(code,str) or re.fullmatch("[A-Z0-9_]{1,96}",code) is None:
            code = "SOAK_RECIPE_PREPARATION_FAILED"
        print(json.dumps({"state":"blocked","code":code}),file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
