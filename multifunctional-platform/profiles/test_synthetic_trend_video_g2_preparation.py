"""Cold preparation-gate tests with test-only signed storage input."""

from contextlib import contextmanager
from copy import deepcopy
from datetime import timedelta
import hashlib
import json
from types import SimpleNamespace

import pytest

import synthetic_trend_video_g2_preparation as candidate
from storage_admission import SNAPSHOT_READY_FILE, SNAPSHOT_READY_SCHEMA
from synthetic_trend_video_g2 import EXPIRES_AT, INSTANCE_ID, REQUEST_ID, SELECTED_AT
from test_storage_governance_runtime import (
    POLICY_KEY_ID, POLICY_PRIVATE_KEY, SNAPSHOT_KEY_ID, SNAPSHOT_PRIVATE_KEY,
    public_key_pem, runtime_policy, runtime_snapshot, signed,
)


NOW = SELECTED_AT + timedelta(minutes=5)


def _storage_env(tmp_path, *, stale=False):
    root = tmp_path / "input"
    trust = tmp_path / "trust"
    root.mkdir()
    trust.mkdir()
    root = root.resolve(strict=True)
    trust = trust.resolve(strict=True)

    def stamp(value):
        return value.isoformat().replace("+00:00", "Z")

    policy = runtime_policy()
    policy.pop("signature")
    policy.update(instance_id=INSTANCE_ID, profile="trend_media",
                  valid_from=stamp(NOW - timedelta(days=1)),
                  valid_until=stamp(NOW + timedelta(days=1)))
    policy["measurement_evidence"].update(window_started_at=stamp(NOW - timedelta(days=3)),
                                          window_ended_at=stamp(NOW))
    policy["approval"]["approved_at"] = stamp(NOW)
    snapshot = runtime_snapshot()
    snapshot.pop("signature")
    observed = NOW - timedelta(seconds=601) if stale else NOW
    snapshot.update(instance_id=INSTANCE_ID, profile="trend_media", observed_at=stamp(observed))
    snapshot["metrics"].update(instance_id=INSTANCE_ID, profile="trend_media", observed_at=stamp(observed))
    snapshot["metrics"]["backup_restore"].update(
        last_verified_backup_at=stamp(observed), last_restore_test_at=stamp(observed))
    policy_file = root / "policy.json"
    policy_file.write_text(json.dumps(signed(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)), encoding="utf-8")
    snapshot_file = root / "snapshot.json"
    snapshot_file.write_text(
        json.dumps(signed(snapshot, key_id=SNAPSHOT_KEY_ID, private_key=SNAPSHOT_PRIVATE_KEY)), encoding="utf-8")
    (root / SNAPSHOT_READY_FILE).write_text(
        json.dumps({"schema": SNAPSHOT_READY_SCHEMA, "snapshot_sha256": hashlib.sha256(snapshot_file.read_bytes()).hexdigest()}),
        encoding="utf-8")
    (trust / "policy.pem").write_bytes(public_key_pem(POLICY_PRIVATE_KEY))
    (trust / "snapshot.pem").write_bytes(public_key_pem(SNAPSHOT_PRIVATE_KEY))
    return {
        "EDITORIAL_STORAGE_ADMISSION_MODE": "required",
        "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(root),
        "STORAGE_ADMISSION_DEVICE": "8:1",
        "STORAGE_ADMISSION_MOUNT_ROOT": "/",
        "STORAGE_ADMISSION_DIRECTORY_INODE": "1",
        "EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256": hashlib.sha256(policy_file.read_bytes()).hexdigest(),
        "EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID": POLICY_KEY_ID,
        "EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE": str(trust / "policy.pem"),
        "EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID": SNAPSHOT_KEY_ID,
        "EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE": str(trust / "snapshot.pem"),
    }


class Db:
    def __init__(self, *, dbname=None, user=None, rls=(False, False), schema=True):
        self.info = SimpleNamespace(dbname=dbname, user=user)
        self.rls = rls
        self.schema = schema
        self.operations = []
        self.active = False

    @contextmanager
    def transaction(self):
        assert not self.active
        self.active = True
        try:
            yield
        finally:
            self.active = False

    def execute(self, query, params=()):
        assert self.active
        self.operations.append((query, params))
        if query.startswith("SET TRANSACTION READ ONLY") or "pg_advisory_xact_lock" in query:
            return None
        if "pg_roles" in query:
            row = (False,) * 6
        elif "to_regclass" in query:
            row = (self.schema,)
        elif "FROM editorial_media.schema_meta" in query:
            row = (candidate.media.SCHEMA_VERSION, candidate.media.ddl_sha256())
        else:
            assert "row_security_active" in query
            row = self.rls
        return SimpleNamespace(fetchone=lambda: row)


def _fixture(monkeypatch, *, existing=None, rls=(False, False), schema=True):
    import storage_admission

    # This candidate-only fixture validates signed policy semantics. Actual
    # Linux mount and device pins are tested at the descriptor boundary.
    monkeypatch.setattr(storage_admission, "_read_directory_file",
                        lambda directory, filename, _env: (directory / filename).read_bytes())
    trend, control = Db(), Db()
    audit = Db(dbname=candidate.MEDIA_DATABASE, user=candidate.MEDIA_AUDIT_ROLE, rls=rls, schema=schema)
    preview = {"prompt": "The original scene", "workflow_sha256": "2" * 64, "model_id": "pinned-wan",
               "model_sha256": "3" * 64, "seed": 1536, "deadline": EXPIRES_AT.isoformat(),
               "selection_id": "selection-" + "4" * 40, "selection_receipt_sha256": "5" * 64,
               "selection_profile_revision": "sha256:" + "6" * 64, "destination_profile_revision": "sha256:" + "7" * 64,
               "score_snapshot_id": "score-" + "8" * 40, "score_receipt_sha256": "9" * 64,
               "source": {"source_id": "fixture-g2-us"}, "video_generation_terms_sha256": "a" * 64,
               "model_license_sha256": "b" * 64, "repack_card_sha256": "c" * 64,
               "frames": 9, "fps": 8, "width": 192, "height": 192}
    calls = []

    def redraw(trend_connection, destination_connection, *, now):
        assert trend_connection is trend and destination_connection is control and now == NOW
        assert trend.active and control.active and "pg_advisory_xact_lock" in control.operations[-1][0]
        calls.append("exact_preview_under_lock")
        return preview

    def backend(*args):
        calls.append("offline_backend")
        return candidate.BACKEND_SHA256

    def find_job(connection, **scope):
        assert scope == {"instance_id": INSTANCE_ID, "request_id": REQUEST_ID}
        assert connection is audit and connection.active and control.active
        calls.append("scoped_read")
        return deepcopy(existing)

    def forbidden(*args, **kwargs):
        pytest.fail("candidate must not create a durable job or grant")

    monkeypatch.setattr(candidate, "preview_private_video", redraw)
    monkeypatch.setattr(candidate, "_read_backend_binding", backend)
    monkeypatch.setattr(candidate.media, "load_job", find_job)
    monkeypatch.setattr(candidate.media, "prepare_job", forbidden)
    monkeypatch.setattr(candidate.media, "initialize", forbidden)
    return ((trend, control, audit), preview, calls)


@pytest.mark.parametrize(("schema", "rls", "blocker"), [
    (False, (False, False), "G2_VIDEO_MEDIA_SCHEMA_REQUIRED"),
    (True, (False, False), "G2_VIDEO_MEDIA_SCOPE_RLS_REQUIRED"),
    (True, (True, True), "G2_VIDEO_EXACT_MEDIA_ROLE_AND_RUNTIME_PROMOTION_REQUIRED"),
])
def test_fresh_signed_preparation_only_yields_held_candidate(monkeypatch, tmp_path, schema, rls, blocker):
    connections, preview, calls = _fixture(monkeypatch, schema=schema, rls=rls)
    environment = _storage_env(tmp_path)
    result = candidate.inspect_private_preparation(
        *connections, expected_preview_sha256=candidate.preview_sha256(preview), editorial_root=tmp_path,
        storage_env=environment, now=NOW)
    assert result["blocker"] == blocker and result["state"] == "candidate_only"
    assert not result["runtime_authorized"] and not result["executable"] and not result["prepared_job_written"]
    assert result["submit_count"] == result["external_sends"] == 0
    snapshot = result["snapshot"]
    admission = snapshot["parameters"]["storage_preparation_admission"]
    assert admission["operation"] == "new_preparation"
    assert admission["policy_sha256"] == environment["EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256"]
    assert snapshot["parameters"]["binding_version"] == candidate.G2_HELD_BINDING_VERSION
    assert snapshot["parameters"]["runtime_authorized"] is False
    assert candidate.typed_held_snapshot(result)["deadline"] == EXPIRES_AT
    with pytest.raises(ValueError, match="G2_VIDEO_EXACT_HELD_CANDIDATE_REQUIRED"):
        candidate.typed_held_snapshot({**result, "request_id": "unapproved-scope"})
    assert calls == ["exact_preview_under_lock", "offline_backend", *(["scoped_read"] if schema else [])]


@pytest.mark.parametrize("defect", ["changed_preview", "stale", "tampered", "synthetic_mode"])
def test_rejected_late_gate_never_reads_or_writes_media(monkeypatch, tmp_path, defect):
    connections, preview, calls = _fixture(monkeypatch)
    environment = _storage_env(tmp_path, stale=defect == "stale")
    expected = candidate.preview_sha256(preview)
    if defect == "changed_preview":
        preview["destination_profile_revision"] = "sha256:" + "0" * 64
    elif defect == "tampered":
        path = tmp_path / "input/snapshot.json"
        data = json.loads(path.read_bytes())
        data["metrics"]["volumes"][0]["free_bytes"] += 1
        path.write_text(json.dumps(data), encoding="utf-8")
    elif defect == "synthetic_mode":
        environment["EDITORIAL_STORAGE_ADMISSION_MODE"] = "synthetic_test"
    with pytest.raises(ValueError, match="G2_VIDEO_(PREVIEW_PIN_MISMATCH|STORAGE_PREPARATION_DENIED|SIGNED_RUNTIME_STORAGE_REQUIRED)"):
        candidate.inspect_private_preparation(
            *connections, expected_preview_sha256=expected, editorial_root=tmp_path, storage_env=environment, now=NOW)
    assert calls in ([], ["exact_preview_under_lock"])
    assert not connections[-1].operations


@pytest.mark.parametrize("state", ["prepared", "submit_unknown", "completed"])
def test_existing_job_remains_read_only_and_blocks_candidate(monkeypatch, tmp_path, state):
    existing = {"state": state, "remote_job_id": "known" if state == "completed" else None}
    before = deepcopy(existing)
    connections, preview, calls = _fixture(monkeypatch, existing=existing)
    environment = _storage_env(tmp_path)
    with pytest.raises(ValueError, match="G2_VIDEO_EXISTING_REQUEST_RECONCILE_REQUIRED"):
        candidate.inspect_private_preparation(
            *connections, expected_preview_sha256=candidate.preview_sha256(preview), editorial_root=tmp_path,
            storage_env=environment, now=NOW)
    assert calls[-1] == "scoped_read" and existing == before
