"""Replay the selected trend, generation history, byte QA and independently pinned review."""

import base64
import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from max_postiz_agent.config import parse_json

from media_candidate_gate import verify_image_bytes
from media_generation_store import load_events, load_job
from media_video_qa import verify_video_bytes
from soak_c05_reader import open_store, read_asset
from soak_profile_evidence import check_window, digest, parser_for, result, stores
from trend_store import load_selection_receipt, replay_score_snapshot, replay_selection


def replay_qa(head, raw, saved):
    receipt = saved["receipt"]
    candidate = {**head["asset"], "byte_length": len(raw), "media_type": head["media_type"],
                 "width": receipt["width"], "height": receipt["height"]}
    if digest(receipt) != saved["receipt_sha256"]:
        raise ValueError("SOAK_MEDIA_QA_RECEIPT_MISMATCH")
    if saved["kind"] == "image":
        checked = verify_image_bytes(candidate, raw)
    elif saved["kind"] == "video":
        candidate["duration_seconds"] = receipt["duration_seconds"]
        checked = verify_video_bytes(candidate, raw)
    else:
        raise ValueError("SOAK_MEDIA_KIND_UNSUPPORTED")
    repeated = checked["receipt"].copy()
    original = receipt.copy()
    if saved["kind"] == "video":
        # Measured decoder elapsed time changes even for identical MP4 input.
        repeated.pop("elapsed_seconds")
        original.pop("elapsed_seconds")
    if (checked["state"] != saved["state"] or checked["state"] not in ("image_bytes_verified", "video_bytes_verified")
            or repeated != original):
        raise ValueError("SOAK_MEDIA_QA_REPLAY_FAILED")


def check_scoped_review(store, review_ref, rights, scope, binding):
    """Read a pinned review, or one signed by a separately pinned fixture reviewer."""
    if rights["status"] != "verified" or scope["use"] not in rights["allowed_uses"]:
        raise ValueError("SOAK_GENERATED_MEDIA_REVIEW_UNCONFIRMED")
    _, review_bytes = read_asset(store, review_ref, 65536)
    review = parse_json(review_bytes.decode("utf-8"))
    if review_ref["sha256"] in rights["evidence_hashes"] and review == scope:
        return
    if (not isinstance(review, dict) or set(review) != {"version","authority","statement","signature"}
            or review["version"] != "synthetic-signed-media-review-v1"):
        raise ValueError("SOAK_GENERATED_MEDIA_REVIEW_UNCONFIRMED")
    authority_ref = review["authority"]
    terms = rights.get("license_terms_sha256")
    if (not terms or terms not in rights["evidence_hashes"]
            or authority_ref["sha256"] not in rights["evidence_hashes"] or authority_ref["sha256"] == terms):
        raise ValueError("SOAK_MEDIA_REVIEW_AUTHORITY_UNCONFIRMED")
    _, authority_bytes = read_asset(store, authority_ref, 65536)
    authority = parse_json(authority_bytes.decode("utf-8"))
    key = authority["public_key"]
    if authority != {"version":"synthetic-media-review-authority-v1","public_key":key,
                     "instance":scope["instance"],"source_id":binding["source_id"],
                     "use":scope["use"],"license_terms_sha256":terms}:
        raise ValueError("SOAK_MEDIA_REVIEW_AUTHORITY_SCOPE_MISMATCH")
    statement = {**scope, **binding, "license_terms_sha256":terms, "version":"synthetic-media-review-v2"}
    if review["statement"] != statement:
        raise ValueError("SOAK_TREND_DRAFT_SCOPE_MISMATCH")
    public = Ed25519PublicKey.from_public_bytes(base64.b64decode(key, validate=True))
    payload = json.dumps(statement, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode()
    public.verify(base64.b64decode(review["signature"], validate=True), payload)


def verify(args):
    with (stores(args, "trend-media", "trend", "jobs") as (dbs, record, settings, pin, material, epoch),
          open_store(args.token_file) as store):
        scope = {"instance_id": args.instance, "selection_id": args.selection_id}
        selection = load_selection_receipt(dbs["trend"], **scope)
        checked = replay_selection(dbs["trend"], **scope)
        if not checked["matches_recorded"] or selection["policy"].get("profile_revision") != args.profile_revision:
            raise ValueError("SOAK_TREND_SELECTION_MISMATCH")
        check_window(checked["selection"]["selected_at"], epoch)
        job_scope = {"instance_id": args.instance, "request_id": args.job_id}
        job = load_job(dbs["jobs"], **job_scope)
        if not job or job["state"] != "completed" or digest(job["snapshot"]) != job["request_sha256"]:
            raise ValueError("SOAK_GENERATION_INCOMPLETE")
        check_window(job["created_at"], epoch)
        params = job["snapshot"]["parameters"]
        selected = [t for t in checked["selection"]["selected"] if t["snapshot_id"] == params.get("score_snapshot_id")]
        if (params.get("selection_id") != args.selection_id or len(selected) != 1
                or not replay_score_snapshot(dbs["trend"], instance_id=args.instance,
                                             snapshot_id=selected[0]["snapshot_id"])["matches_recorded"]):
            raise ValueError("SOAK_GENERATION_TOPIC_BINDING_MISMATCH")
        topic = selected[0]
        history = load_events(dbs["jobs"], **job_scope)
        saved = [e["payload"]["media_qa"] for e in history if "media_qa" in e["payload"]]
        if len(saved) != 1 or history[-1]["revision"] != job["revision"]:
            raise ValueError("SOAK_GENERATION_QA_MISSING")
        qa = saved[0]
        ref = qa["asset_ref"]
        head, raw = read_asset(store, ref, 104_857_600)
        kind = job["snapshot"]["media_kind"]
        if (head != qa["c05_record"] or ref["sha256"] != job["result"]["sha256"]
                or qa["qa_result"]["kind"] != kind or record["config"]["media"][kind+"_generation_enabled"] is not True):
            raise ValueError("SOAK_GENERATION_C05_MISMATCH")
        replay_qa(head,raw,qa["qa_result"])
        # A reviewed source document must have been independently pinned in the profile.
        # The download or generation receipt itself cannot authorize use of the bytes.
        review_ref = json.loads(args.review_ref_file.read_bytes())
        source = next(s for s in record["config"]["sources"] if
                      s["url"] == settings.source(material.source_id)["endpoint"])
        rights = source["rights"]
        scope = {"version":"synthetic-media-review-v1", "instance":args.instance, "use":kind,
                 "topic_id":topic["topic_id"],"topic_label":topic["topic_label"],"source_url":material.url,
                 "asset_sha256":ref["sha256"], "workflow_sha256":job["snapshot"]["workflow_sha256"],
                 "title":pin["draft"]["title"],"body_sha256":digest(pin["draft"]["body"]),
                 "visual_quality":"passed","topic_match":"passed","rights":"verified","duplicate_check":"passed"}
        check_scoped_review(store, review_ref, rights, scope, {
            "source_id":source["source_id"],"profile_revision":args.profile_revision,
            "selection_id":args.selection_id,"job_id":args.job_id,"epoch":epoch,
            "generation_request_sha256":job["request_sha256"]})
        if (not material.url.startswith("https://")
                or material.title != topic["topic_label"] or material.title != pin["draft"]["title"]
                or material.text != pin["draft"]["body"] or topic["topic_label"] not in material.text):
            raise ValueError("SOAK_TREND_DRAFT_SCOPE_MISMATCH")
        proof = result(args,"trend-media",pin,material,{"instance":args.instance,"revision":record["revision"],
                       "selection":args.selection_id,"score":topic["snapshot_id"],"job":args.job_id,
                       "job_request_sha256":job["request_sha256"],"asset":ref,
                       "qa":qa["qa_result"]["receipt_sha256"],"review":review_ref})
        return {**proof,"media_sha256":[ref["sha256"]],"media_asset_ref":ref}


if __name__ == "__main__":
    parser = parser_for("trend-media", ("selection-id","job-id"),
                        ("trend-dsn-file","jobs-dsn-file","token-file","review-ref-file"))
    print(json.dumps(verify(parser.parse_args()),sort_keys=True))
