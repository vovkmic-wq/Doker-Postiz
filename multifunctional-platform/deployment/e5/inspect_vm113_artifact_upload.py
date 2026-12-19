"""Read-only reconciliation for one exact C05 upload operation."""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx

CONTRACT_SHA256 = "908e707339326297f98cfa92bd94468536afebf163a1b04cdf71cd37c48e65e9"


def main() -> None:
    operation_id = os.environ["S06_UPLOAD_OPERATION_ID"]
    token = Path(os.environ["S06_CLIENT_TOKEN_FILE"]).read_text(encoding="utf-8").strip()
    with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
        response = client.post(
            os.environ.get("S06_BASE_URL", "http://artifact-store:18006")
            + "/v1/artifact-store/inspect-upload",
            json={"operation_id": operation_id},
            headers={
                "Authorization": f"Bearer {token}",
                "X-Recept-Contract": "1",
                "X-Recept-Contract-SHA256": CONTRACT_SHA256,
            },
        )
    try:
        result = response.json()
    except ValueError:
        result = None
    if response.status_code != 200 or not isinstance(result, dict):
        raise RuntimeError(f"S06_INSPECT_FAILED:{response.status_code}")
    upload = result.get("upload") if isinstance(result.get("upload"), dict) else {}
    print(json.dumps({
        "operation_id": operation_id,
        "status": response.status_code,
        "state": result.get("state"),
        "upload_id": upload.get("upload_id"),
        "next_offset": upload.get("next_offset"),
        "record_sha256": (result.get("record", {}).get("asset", {}).get("sha256")
                          if isinstance(result.get("record"), dict) else None),
    }, sort_keys=True))


if __name__ == "__main__":
    main()
