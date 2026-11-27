"""Render the seven-role VM113 Compose test with independently pinned images and bounded resources."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess


def prepare(root):
    root = root.resolve()
    fixture = root / "fixture"
    keys = fixture / "keys"
    seed = fixture / "seed"
    meta = json.loads((root / "manifest.json").read_bytes())
    p = "e8_recipe_" + meta["commit"][:7]
    image = (root / "recipe-roles.image-id").read_text().strip()
    policy_id = json.loads((seed / "event.json").read_bytes())["envelope"]["policy_version"]
    if policy_id not in {"vm113-recipe-preparation-2", "vm113-recipe-preparation-3", "vm113-recipe-preparation-4"}:
        raise ValueError("RECIPE_FIXTURE_POLICY_UNEXPECTED")
    env = {
        "EDITORIAL_BASE": meta["editorial_base"],
        "RECIPE_POLICY_ID": policy_id,
        "C05_PIN_PUBLIC_KEY_FILE": keys / "verify.pem",
        "C05_PIN_KEY_ID": "recipe-test-key",
        "S02_MODEL_POLICY_FILE": seed / "policy.json",
        "S13_NATIVE_IMAGE": meta["opencode_image"],
        "S13_OPENCODE_RUNTIME_DIR": fixture / "runtime",
        "S15_PROVIDER_PROFILE_FILE": seed / "provider.json",
        "S15_PROVIDER_BEARER_FILE": keys / "provider",
        "S10_EVIDENCE_DIR": seed,
    }
    for net in ("recept", "language", "madlad", "ministral"):
        env["RECIPE_" + net.upper() + "_NETWORK"] = p + "_" + net
    # Only the attested, already-created model network may be borrowed.
    shared_id = os.environ.get("RECIPE_BORROW_MINISTRAL_NETWORK_ID")
    if shared_id:
        if not re.fullmatch(r"[0-9a-f]{64}", shared_id):
            raise ValueError("RECIPE_BORROW_NETWORK_INVALID")
        network, = json.loads(subprocess.check_output(["docker", "network", "inspect", shared_id]))
        if (network["Id"] != shared_id or not network["Internal"]
                or not re.fullmatch(r"e8_recipe_[0-9a-f]{7}_ministral", network["Name"])):
            raise ValueError("RECIPE_BORROW_NETWORK_INVALID")
        env["RECIPE_MINISTRAL_NETWORK"] = network["Name"]
    names = {
        "S02": "recipe-orchestrator",
        "S09": "recipe-translator",
        "S10": "recipe-reviewer",
        "S12": "model-gateway",
        "S13": "opencode",
        "S14": "translation-runtime",
        "S15": "review-runtime",
    }
    for role in names:
        env[role + "_IDENTITY"] = "recipe-" + role.lower()
        env[role + "_TOKEN_FILE"] = keys / (role.lower() + ".token")
        if role in {"S12", "S13", "S14", "S15"}:
            env[role + "_CALLERS_FILE"] = keys / "callers.json"
    path = fixture / "compose.env"
    override = fixture / "override.json"

    def write_stable(path, raw):
        if path.exists():
            if path.read_text() != raw:
                raise ValueError("RECIPE_RENDER_CONFLICT")
        else:
            with path.open("x") as stream:
                stream.write(raw)

    write_stable(path, "".join(k + "=" + str(v) + "\n" for k, v in sorted(env.items())))
    limits = {
        name: {
            "image": image,
            "pull_policy": "never",
            "mem_limit": "192m",
            "memswap_limit": "192m",
            "cpus": 0.6,
            "pids_limit": 96,
            "labels": {"recipe.fixture": root.name},
        }
        for name in names.values()
    }
    limits["opencode-native"] = {"labels": {"recipe.fixture": root.name}}
    write_stable(override, json.dumps({"services": limits}, sort_keys=True))
    if not re.fullmatch("sha256:[0-9a-f]{64}", image):
        raise ValueError("RECIPE_IMAGE_ID_INVALID")
    args = [
        "docker",
        "compose",
        "-p",
        p,
        "--env-file",
        str(path),
        "-f",
        str(root / "context/multifunctional-platform/profiles/compose.recipe-roles.yaml"),
        "-f",
        str(override),
    ]
    cfg = json.loads(subprocess.check_output(args + ["config", "--format", "json"]))
    if set(cfg["services"]) != set(names.values()) | {"opencode-native"}:
        raise ValueError("RECIPE_COMPOSE_UNEXPECTED_ROLES")
    for name, c in cfg["services"].items():
        if len(c.get("tmpfs",[]))!=1 or not c["tmpfs"][0].startswith("/tmp:"):
            raise ValueError("RECIPE_COMPOSE_TMPFS_INVALID")
        if c.get("ports") or c["image"] != (meta["opencode_image"] if name == "opencode-native" else image):
            raise ValueError("RECIPE_COMPOSE_UNEXPECTED_IMAGE_OR_PORT")
    write_stable(fixture / "compose-argv.json", json.dumps(args))
    print(json.dumps({"services": len(cfg["services"]), "image": image, "project": p}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    prepare(parser.parse_args().root)
