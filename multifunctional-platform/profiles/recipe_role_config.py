"""Pinned 0.15.28 role identities, C05 verification, and private Compose peers."""

import json
import os
from importlib.metadata import version
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from recipe_normalizer_runner import _read_secret, _reject_local_signing
from recipe_rules_asset import C05RecipeRulesAdapter
from recept_asset_store import ReceptAssetStore
from recept_http import CONTRACT_DIR, ReceptHTTPClient


def configured(role):
    if (
        role not in {"S02", "S09", "S10", "S12", "S13", "S14", "S15"}
        or version("max-postiz-agent") != "0.15.28"
    ):
        raise ValueError("RECIPE_ROLE_OR_VERSION_INVALID")
    service = json.loads((CONTRACT_DIR / "ROLE_HANDOFFS.json").read_bytes())["roles"][role]["service"]
    identity = os.environ["RECIPE_IDENTITY"]
    policy = json.loads(Path(os.environ["S02_MODEL_POLICY_FILE"]).read_bytes())
    if policy.get("scope") != "synthetic-recipes-prepare" or policy["stages"] != ["translate", "review"]:
        raise ValueError("RECIPE_PREPARATION_POLICY_INVALID")
    pub = serialization.load_pem_public_key(Path(os.environ["C05_PIN_PUBLIC_KEY_FILE"]).read_bytes())
    if not isinstance(pub, Ed25519PublicKey):
        raise ValueError("C05_PIN_PUBLIC_KEY_INVALID")
    peers = (
        "state-store",
        "job-api",
        "artifact-store",
        "model-gateway",
        "opencode",
        "translation-runtime",
        "review-runtime",
    )
    client = ReceptHTTPClient(
        role=role,
        services={s: "http://" + s + ":8000" for s in peers},
        tokens={service: _read_secret(os.environ["RECEPT_TOKEN_FILE"])},
        timeout=10,
    )

    def model_timeout(request):
        if request.url.path in {
            "/v1/model-gateway/infer",
            "/v1/opencode/infer",
            "/v1/translation-runtime/infer",
            "/v1/review-runtime/infer",
        }:
            request.extensions["timeout"]["read"] = (
                max(policy[stage]["timeout_seconds"] for stage in ("translate", "review")) + 15
            )

    client.client.event_hooks["request"].append(model_timeout)
    adapter = C05RecipeRulesAdapter(
        ReceptAssetStore(client),
        principal={"subject": identity, "read_scopes": ["preparation"], "write_scopes": ["preparation"]},
        signer=_reject_local_signing,
        verifier=pub.verify,
        key_id=os.environ["C05_PIN_KEY_ID"],
    )
    return client, adapter, policy, identity
