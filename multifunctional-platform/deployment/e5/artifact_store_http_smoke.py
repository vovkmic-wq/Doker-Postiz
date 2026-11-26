"""Cross-container C05/S06 upload, pin, readback and idempotency smoke."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization

from recept_asset_store import ReceptAssetStore
from recept_http import ReceptHTTPClient
from recipe_rules_asset import C05RecipeRulesAdapter


def main() -> None:
    token = Path(os.environ["S06_CLIENT_TOKEN_FILE"]).read_text(encoding="utf-8").strip()
    public_key = serialization.load_pem_public_key(
        Path(os.environ["S06_PIN_PUBLIC_KEY_FILE"]).read_bytes()
    )
    key_id = os.environ["S06_PIN_KEY_ID"]
    client = ReceptHTTPClient(
        role="S08",
        services={"artifact-store": os.environ.get(
            "S06_BASE_URL", "http://artifact-store:18006"
        )},
        tokens={"normalizer": token},
    )
    store = ReceptAssetStore(client)
    adapter = C05RecipeRulesAdapter(
        store,
        principal={"subject": "recipe-normalizer", "read_scopes": ["preparation"],
                   "write_scopes": ["preparation"]},
        signer=lambda _: b"",
        verifier=lambda signature, payload: public_key.verify(signature, payload),
        key_id=key_id,
    )
    try:
        asset, pin = adapter.ensure_rules_asset_with_pin()
        record = store.head({}, {"asset": asset})
        raw_parts = []
        offset = 0
        while True:
            chunk = store.read_chunk({}, {"asset": asset, "offset": offset,
                                          "max_bytes": 262144})
            data = base64.b64decode(chunk["data_base64"], validate=True)
            raw_parts.append(data)
            offset += len(data)
            if chunk["eof"]:
                break
            if not data:
                raise RuntimeError("S06_READBACK_NO_PROGRESS")
        raw = b"".join(raw_parts)
        digest = hashlib.sha256(raw).hexdigest()
        if (record.get("integrity") != "verified" or record.get("asset") != asset
                or digest != asset["sha256"] or pin.get("key_id") != key_id):
            raise RuntimeError("S06_READBACK_MISMATCH")
        again, same_pin = adapter.ensure_rules_asset_with_pin()
        if again != asset or same_pin != pin:
            raise RuntimeError("S06_IDEMPOTENCY_MISMATCH")
        print(json.dumps({"S06_HTTP": "passed", "C05": "passed",
                          "asset_sha256": digest, "bytes": len(raw),
                          "pin": "verified", "repeat": "same_asset_same_pin"},
                         sort_keys=True))
    finally:
        client.close()


if __name__ == "__main__":
    main()
