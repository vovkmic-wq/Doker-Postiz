"""Authenticate to the private OpenCode process and report its exact runtime identity."""
from importlib.metadata import version
import json
from pathlib import Path
import sys
import time

import httpx

from max_postiz_agent.adapters import OpenCode
from max_postiz_agent.config import Settings


def main():
    access = Path("/runtime/data/opencode-runtime/access.json")
    with httpx.Client(base_url="http://127.0.0.1:4108", trust_env=False, timeout=2) as client:
        deadline = time.monotonic() + 75
        while time.monotonic() < deadline:
            try:
                cred = json.loads(access.read_bytes())
                if cred["base_url"] != "http://127.0.0.1:4108" or not cred["password"]:
                    raise ValueError("OpenCode credential scope mismatch")
                response = client.get("/api/info", auth=("opencode", cred["password"]))
                response.raise_for_status()
                info = response.json()
                if info.get("version") != "2.0.17" or version("max-postiz-agent") != "0.15.28":
                    raise ValueError("OpenCode version mismatch")
                options = dict(adapter_mode="live", required_version="2.0.17",
                               base_url_env="E8_PROBE_BASE", auth_secret_env="E8_PROBE_AUTH",
                               model_id_env="E8_PROBE_MODEL", task_timeout_seconds=2,
                               local_access_path="data/opencode-runtime/access.json")
                native = OpenCode(Settings(Path("/runtime"), {"opencode": options}, {}, {}))
                try:
                    if native.base_url != cred["base_url"] or native.probe().get("reported_version") != "2.0.17":
                        raise ValueError("Native client could not verify private runtime")
                finally:
                    native.client.close()
                print('{"agent_version":"0.15.28","opencode_version":"2.0.17","authenticated":true,"native_client":true}')
                return 0
            except (FileNotFoundError, httpx.ConnectError, httpx.TimeoutException):
                time.sleep(0.5)
    print("OPENCODE_STARTUP_TIMEOUT", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
