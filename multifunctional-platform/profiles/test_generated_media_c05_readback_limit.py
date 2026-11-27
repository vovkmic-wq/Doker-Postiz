"""Exercise the S06 transport limit with a PNG spanning more than one chunk."""

import hashlib
import io

from PIL import Image

from artifact_store import VolumeAssetStore
from generated_media_c05_qa import persist_and_inspect
from test_generated_media_c05_qa import PREPARATION, _test_qa, _validate


def test_generated_png_reads_multiple_s06_chunks(tmp_path):
    stream = io.BytesIO()
    Image.new("RGB", (400, 300), "yellow").save(stream, format="PNG", compress_level=0)
    raw = stream.getvalue()
    assert 262144 < len(raw) < 2 * 262144
    reads = []

    class TransportLimitedStore(VolumeAssetStore):
        def read_chunk(self, principal, request):
            assert 1 <= request["max_bytes"] <= 262144
            reads.append((request["offset"], request["max_bytes"]))
            return super().read_chunk(principal, request)

    receipt = persist_and_inspect(
        TransportLimitedStore(tmp_path / "store"), PREPARATION, raw,
        instance_id="trend-media", request_id="large-png", width=400, height=300,
        validate_contract=_validate, qa_executor=_test_qa,
    )
    assert reads == [(0, 262144), (262144, len(raw) - 262144)]
    assert receipt["readback_sha256"] == hashlib.sha256(raw).hexdigest()
