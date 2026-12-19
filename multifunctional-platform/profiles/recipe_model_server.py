"""Start the private HTTP facade of a single native recipe model service."""

import json
import os
from pathlib import Path

import uvicorn
from max_postiz_agent.config import Settings

from effect_executor import EffectExecutor
from recipe_madlad_runtime import MadladRuntime
from recipe_model_http import create_model_app
from recipe_model_worker import ModelAssets
from recipe_normalizer_runner import _read_secret
from recipe_normalizer_worker import _sha
from recipe_review_gateway import ReviewGateway
from recipe_review_wire import NativeJournal, ProviderFacade, SessionFacade, forward_session
from recipe_role_config import configured


class RequestBackend:
    def __init__(self, factory):
        self.factory = factory

    def infer(self, req):
        return self.factory(req["trace_id"]).infer(req)

    def status(self, req):
        return self.factory("recipe-status").status(req)


def build(role, client, adapter, policy, identity, root):
    def runtime(trace):
        assets = ModelAssets(adapter, trace)
        gate = EffectExecutor(state_client=client, executor_role=role, executor_identity=identity)
        if role == "S14":
            conf = policy["translate"]
            if conf["executor"] != identity:
                raise ValueError("RECIPE_RUNTIME_IDENTITY_MISMATCH")
            return MadladRuntime(
                journal_path=root / "madlad.sqlite",
                config={"base_url": "http://madlad:18099", "model": conf["pin"]["model_alias"]},
                pin=conf["pin"],
                executor=gate,
                read_asset=assets.read,
                save_native=lambda op, b: assets.save(op, "runtime", b),
            )
        if role == "S12":
            return ReviewGateway(
                journal_path=root / "gateway.sqlite",
                client=client,
                assets=assets,
                invoke_session=lambda req: forward_session(req, client, assets),
            )
        conf = policy["review"]
        if conf["actors"][role] != identity:
            raise ValueError("RECIPE_RUNTIME_IDENTITY_MISMATCH")
        if role == "S13":
            opts = {
                "base_url_env": "RECIPE_LOCAL_OPENCODE_URL",
                "model_id_env": "RECIPE_LOCAL_OPENCODE_MODEL",
                "auth_secret_env": "RECIPE_LOCAL_OPENCODE_PASSWORD",
                "adapter_mode": "live",
                "generate_transport": "session",
                "required_version": "2.0.17",
                "local_access_path": "data/opencode-runtime/access.json",
                "runtime_dir": "data/opencode-runtime",
                "task_timeout_seconds": conf["timeout_seconds"],
            }
            return SessionFacade(
                journal=NativeJournal(root / "session.sqlite"),
                client=client,
                executor=gate,
                settings=Settings(Path("/runtime"), {"opencode": opts}, {}, {}),
                assets=assets,
            )
        if role == "S15":
            native = json.loads(Path(os.environ["RECIPE_PROVIDER_PROFILE_FILE"]).read_bytes())
            if _sha(native) != conf["pin"]["native_profile"]["sha256"]:
                raise ValueError("RECIPE_PROVIDER_PROFILE_MISMATCH")
            return ProviderFacade(
                journal=NativeJournal(root / "provider.sqlite"),
                executor=gate,
                assets=assets,
                pin=conf["pin"],
                provider_policy=native,
            )
        raise ValueError("RECIPE_RUNTIME_ROLE_INVALID")

    return runtime("recipe-provider") if role == "S15" else RequestBackend(runtime)


def main():
    role = os.environ["RECIPE_ROLE"]
    if role not in {"S12", "S13", "S14", "S15"}:
        raise ValueError("RECIPE_RUNTIME_ROLE_INVALID")
    client, adapter, policy, identity = configured(role)
    try:
        backend = build(role, client, adapter, policy, identity, Path("/var/lib/recipe-role"))
        credentials = json.loads(Path(os.environ["RECEPT_CALLERS_FILE"]).read_bytes())["credentials"]
        token = _read_secret(os.environ["S15_PROVIDER_BEARER_FILE"]) if role == "S15" else None
        uvicorn.run(
            create_model_app(role, backend, credentials, provider_token=token),
            host="0.0.0.0",
            port=8000,
            access_log=False,
            log_level="warning",
        )
    finally:
        client.close()


if __name__ == "__main__":
    main()
