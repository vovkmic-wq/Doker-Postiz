"""Run S08 and S02 until the exact synthetic recipe job is ready for S09, then stop the two workers."""

import argparse
import json
import subprocess
import time
from pathlib import Path


def prepare(root, phase="full"):
    root = root.resolve()
    fixture = root / "fixture"
    meta = json.loads((root / "manifest.json").read_bytes())
    p = "e8_recipe_" + meta["commit"][:7]
    c = json.loads((fixture / "compose-argv.json").read_bytes())
    label = "recipe.fixture=" + root.name
    seed = fixture / "seed/event.json"
    keys = fixture / "keys"
    app = (root / "recipe-roles.image-id").read_text().strip()
    norm = (root / "normalizer.image-id").read_text().strip()

    def run(*args, check=True):
        return subprocess.run(args, check=check, capture_output=True, text=True)

    def docker(*args):
        return run("docker", *args).stdout.strip()

    db = p + "_db"

    def jobs():
        sql = "SELECT coalesce(json_agg(json_build_object('task',submission->'envelope'->>'task_type','state',state,'id',job_id) ORDER BY job_id),'[]') FROM s04.normalization_job"
        return json.loads(docker("exec", db, "psql", "-XAt", "-U", "postgres", "-d", "recipe_s04", "-c", sql))

    expected = json.loads(seed.read_bytes())["envelope"]
    initial = jobs()
    if phase == "advance":
        if initial != [{"task": "normalize", "state": "succeeded", "id": expected["job_id"]}]:
            raise ValueError("RECIPE_NORMALIZATION_RECEIPT_REQUIRED")
        submitted = json.loads(docker(
            "exec", db, "psql", "-XAt", "-U", "postgres", "-d", "recipe_s04", "-c",
            "SELECT submission->'envelope' FROM s04.normalization_job",
        ))
        if submitted != expected:
            raise ValueError("RECIPE_NORMALIZATION_INPUT_MISMATCH")
    elif initial:
        raise ValueError("RECIPE_EXISTING_JOBS_REQUIRE_RECONCILIATION")

    def start_normalizer():
        normalizer = p + "_s08"
        make = """import json
from pathlib import Path
from recept_http import ReceptHTTPClient
event=json.loads(Path('/inputs/event').read_bytes())
e=event['envelope']
assert e['task_type']=='normalize' and e['policy_version'] in ('vm113-recipe-preparation-2','vm113-recipe-preparation-3','vm113-recipe-preparation-4')
c=ReceptHTTPClient(role='S02',services={'job-api':'http://job-api:8000','state-store':'http://state-store:8000'},tokens={'orchestrator':Path('/inputs/token').read_text()})
source=c.post('state.inspect_outbox',{'event_id':event['event_id']})['entry']['job']
assert all(source[k]==event[k] for k in ('event_id','idempotency_key','envelope','resource'))
resp=c.post('jobs.submit',source)
assert resp['job_id']==e['job_id'] and resp['input_hash']==e['input_hash']
receipt=c.post('state.ack_outbox',{'event_id':source['event_id'],'idempotency_key':source['idempotency_key'],'job_id':e['job_id'],'input_hash':e['input_hash']})
assert receipt['job_id']==e['job_id']
c.close()"""
        docker(
            "run",
            "--rm",
            "--pull",
            "never",
            "--network",
            p + "_recept",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--memory",
            "120m",
            "-v",
            str(seed) + ":/inputs/event:ro",
            "-v",
            str(keys / "s02.token") + ":/inputs/token:ro",
            "--entrypoint",
            "/opt/venv/bin/python",
            app,
            "-c",
            make,
        )
        docker("volume", "create", "--label", label, p + "_s08")
        docker(
            "run",
            "-d",
            "--init",
            "--pull",
            "never",
            "--label",
            label,
            "--name",
            normalizer,
            "--network",
            p + "_recept",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--restart",
            "no",
            "--memory",
            "180m",
            "--memory-swap",
            "180m",
            "--cpus",
            "0.6",
            "--tmpfs",
            "/tmp:mode=1777,size=16m",
            "-v",
            p + "_s08:/var/lib/s08",
            "-v",
            str(keys / "s08.token") + ":/run/secrets/token:ro",
            "-v",
            str(keys / "verify.pem") + ":/run/secrets/key:ro",
            "-e",
            "RECEPT_TOKEN_FILE=/run/secrets/token",
            "-e",
            "C05_PIN_PUBLIC_KEY_FILE=/run/secrets/key",
            "-e",
            "C05_PIN_KEY_ID=recipe-test-key",
            "-e",
            "S08_WORKER_ID=recipe-s08",
            "-e",
            "S08_LEASE_SECONDS=300",
            norm,
        )
        return normalizer

    owned = []
    target = {("normalize", "succeeded")}
    try:
        if phase != "advance":
            owned.append(start_normalizer())
        if phase != "normalize":
            run(*c, "up", "-d", "--no-deps", "--no-build", "recipe-orchestrator")
            orch = run(*c, "ps", "-q", "recipe-orchestrator").stdout.strip()
            if not orch:
                raise ValueError("RECIPE_ORCHESTRATOR_UNAVAILABLE")
            owned.append(orch)
            target.update({("advance-workflow", "succeeded"), ("translate", "accepted")})
        for _ in range(90):
            rows = jobs()
            if {(r["task"], r["state"]) for r in rows} == target and len(rows) == len(target):
                print(json.dumps(rows))
                return
            if any(docker("inspect", "-f", "{{.State.Running}}", k) != "true" for k in owned):
                raise ValueError("RECIPE_PREPARATION_WORKER_STOPPED")
            time.sleep(1)
        raise ValueError("RECIPE_PREPARATION_READBACK_TIMEOUT")
    finally:
        for k in owned:
            if docker("inspect", "-f", '{{index .Config.Labels "recipe.fixture"}}', k) != root.name:
                raise ValueError("RECIPE_WORKER_OWNERSHIP_CHANGED")
        if owned:
            docker("stop", "-t", "20", *owned)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--phase", choices=("full", "normalize", "advance"), default="full")
    args = parser.parse_args()
    prepare(args.root, args.phase)
