"""Replay new review artifacts through C05 after a profile revision has been pinned."""
import base64
from hashlib import sha256
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from artifact_store import VolumeAssetStore
from test_artifact_store import OWNER, put
from soak_verify_trend_media import check_scoped_review


def test_review_pinned_before_generation_cannot_authorize_a_different_job(tmp_path):
    volume = VolumeAssetStore(tmp_path)

    class Reader:
        def head(self, _, req):
            return volume.head(OWNER, req)

        def read_chunk(self, _, req):
            return volume.read_chunk(OWNER, req)

    def asset(document, op):
        return put(volume, json.dumps(document).encode(), "text/plain", op)["asset"]

    signer = Ed25519PrivateKey.generate()
    terms = sha256(b"synthetic media rights").hexdigest()
    public = base64.b64encode(signer.public_key().public_bytes_raw()).decode()
    authority = asset({"version":"synthetic-media-review-authority-v1","public_key":public,
                       "instance":"fixture","source_id":"s","use":"image","license_terms_sha256":terms}, "authority")
    rights = {"status":"verified","allowed_uses":["image"],"license_terms_sha256":terms,
              "evidence_hashes":[terms,authority["sha256"]]}
    scope = {"version":"synthetic-media-review-v1","instance":"fixture","use":"image",
             "asset_sha256":"a"*64, "visual_quality":"passed"}
    binding = {"source_id":"s","job_id":"j","profile_revision":"r","epoch":100}
    statement = {**scope, **binding, "version":"synthetic-media-review-v2","license_terms_sha256":terms}
    payload = json.dumps(statement,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
    envelope = {"version":"synthetic-signed-media-review-v1","statement":statement,"authority":authority,
                "signature":base64.b64encode(signer.sign(payload)).decode()}
    ref = asset(envelope, "review")
    check_scoped_review(Reader(),ref,rights,scope,binding)
    with pytest.raises(ValueError, match="SCOPE_MISMATCH"):
        check_scoped_review(Reader(),ref,rights,scope,{**binding,"job_id":"different"})
    with pytest.raises(ValueError, match="AUTHORITY_UNCONFIRMED"):
        check_scoped_review(Reader(),ref,{**rights,"evidence_hashes":[terms]},scope,binding)
    forged = asset({**envelope,"signature":base64.b64encode(bytes(64)).decode()}, "wrong-signature")
    with pytest.raises(InvalidSignature):
        check_scoped_review(Reader(),forged,rights,scope,binding)
    legacy = asset(scope, "v1")
    check_scoped_review(Reader(),legacy,{**rights,"evidence_hashes":[terms,legacy["sha256"]]},scope,binding)
