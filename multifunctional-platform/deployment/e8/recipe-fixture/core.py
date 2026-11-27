"""Start C03/C04 from the isolated VM113 build after C05 sealed the synthetic source and policy."""

import argparse
from pathlib import Path
import json
import subprocess
import time


def start(root):
    root = root.resolve()
    manifest = json.loads((root / "manifest.json").read_bytes())
    prefix = "e8_recipe_" + manifest["commit"][:7]
    fixture = root / "fixture"
    keys = fixture / "keys"
    policy = fixture / "seed/policy.json"
    if not policy.is_file() or json.loads(policy.read_bytes()).get("scope") != "synthetic-recipes-prepare":
        raise ValueError("RECIPE_SEED_REQUIRED")
    marker = "recipe.fixture=" + root.name
    net = prefix + "_recept"

    def docker(*args):
        return subprocess.run(["docker", *args], check=True, capture_output=True).stdout.decode().strip()

    n = json.loads(docker("network", "inspect", net))[0]
    if not n["Internal"] or n["Labels"].get("recipe.fixture") != root.name:
        raise ValueError("RECIPE_NETWORK_MISMATCH")
    for role, suffix, sql in (("S03", "state-store", "s03"), ("S04", "job-api", "s04")):
        name = prefix + "_" + sql
        binds = {
            "dsn": keys / (sql + ".dsn"),
            "callers": keys / "callers.json",
            "keys": keys / "pin-keys.json",
        }
        env = {
            role + "_HOST": "0.0.0.0",
            role + "_PORT": "8000",
            role + "_DATABASE_DSN_FILE": "/run/secrets/dsn",
            role + "_CREDENTIALS_FILE": "/run/secrets/callers",
            role + "_PIN_KEYS_FILE": "/run/secrets/keys",
        }
        if role == "S03":
            binds.update(permit=keys / "permit", policy=policy)
            env.update(S03_PERMIT_KEY_FILE="/run/secrets/permit", S02_MODEL_POLICY_FILE="/run/secrets/policy")
        else:
            binds.update(claim=keys / "claim", state=keys / "s04.token")
            env.update(
                S04_CLAIM_KEY_FILE="/run/secrets/claim",
                S04_STATE_TOKEN_FILE="/run/secrets/state",
                S04_STATE_URL="http://state-store:8000",
            )
        image = (root / (suffix + ".image-id")).read_text().strip()
        args = [
            "run",
            "-d",
            "--pull",
            "never",
            "--restart",
            "no",
            "--network",
            net,
            "--network-alias",
            suffix,
            "--name",
            name,
            "--label",
            marker,
            "--memory",
            "180m",
            "--memory-swap",
            "180m",
            "--cpus",
            "0.5",
            "--pids-limit",
            "64",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--tmpfs",
            "/tmp:mode=1777,size=16m",
        ]
        for key, path in binds.items():
            args += ["--mount", f"type=bind,src={path},dst=/run/secrets/{key},readonly"]
        for key, val in env.items():
            args += ["-e", key + "=" + val]
        # Resume the same private instance only if name, immutable image and fixture label agree.
        existing = subprocess.run(["docker", "container", "inspect", name], capture_output=True)
        if existing.returncode:
            docker(*args, image)
        else:
            info = json.loads(existing.stdout)[0]
            if (
                info["Image"] != image
                or info["Config"]["Labels"].get("recipe.fixture") != root.name
                or not info["State"]["Running"]
            ):
                raise ValueError("RECIPE_COMPONENT_RECONCILE_REQUIRED")
        for _ in range(30):
            health = subprocess.run(
                [
                    "docker",
                    "exec",
                    name,
                    "/opt/venv/bin/python",
                    "-c",
                    "import urllib.request as r; assert r.urlopen('http://127.0.0.1:8000/health/ready',timeout=2).status==200",
                ],
                capture_output=True,
            )
            if health.returncode == 0:
                break
            time.sleep(1)
        else:
            raise ValueError("RECIPE_CORE_UNREADY_" + role)
        print(role, "ready", image, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    start(parser.parse_args().root)
