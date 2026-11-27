"""Read exact C05 records and independently hash every bounded chunk."""

import base64
from contextlib import contextmanager
from hashlib import sha256

from recept_asset_store import ReceptAssetStore
from recept_http import ReceptHTTPClient


@contextmanager
def open_store(token_file):
    client = ReceptHTTPClient(role="S19", services={"artifact-store": "http://artifact-store:8000"},
                              tokens={"reserve-worker": token_file.read_text().strip()})
    try:
        yield ReceptAssetStore(client)
    finally:
        client.close()


def read_asset(store, ref, limit, *, principal=None):
    principal = {} if principal is None else principal
    head = store.head(principal, {"asset": ref})
    size = head["byte_length"]
    if head["asset"] != ref or head["integrity"] != "verified" or type(size) != int or not 0 < size <= limit:
        raise ValueError("SOAK_C05_HEAD_INVALID")
    content = bytearray()
    while len(content) < size:
        length = min(size - len(content), 262144)
        chunk = store.read_chunk(principal, {"asset": ref, "offset": len(content), "max_bytes": length})
        raw = base64.b64decode(chunk["data_base64"], validate=True)
        if chunk["asset"] != ref or chunk["offset"] != len(content) or not 0 < len(raw) <= length:
            raise ValueError("SOAK_C05_RANGE_MISMATCH")
        content.extend(raw)
    if sha256(content).hexdigest() != ref["sha256"]:
        raise ValueError("SOAK_C05_DIGEST_MISMATCH")
    return head, bytes(content)
