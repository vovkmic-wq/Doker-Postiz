"""Synthetic privacy, freshness and append-only checks for the application metrics observer."""

from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
import json
from types import SimpleNamespace
import time

import pytest

import application_metrics_observer as observer


INSTANCE = "news-fixture"
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
STAMP = "2026-11-29T12:00:00Z"
HASH = "a" * 64


def _metric(value, at=STAMP):
    return {"state": "observed", "measured_at": at, "value": value}


def probe(snapshot_at=STAMP):
    return {
        "schema": "editorial-application-probe-v2",
        "instance_id": INSTANCE,
        "profile": "news",
        "snapshot_at": snapshot_at,
        "metrics": {
            "source_lag": _metric([{"source_key": "src-0123456789abcdef", "lag_seconds": 12}], snapshot_at),
            "reserve_ready_count": _metric(6, snapshot_at),
            "reserve_oldest_age_seconds": _metric(120, snapshot_at),
            "pending_count": _metric(2, snapshot_at),
            "unknown_count": _metric(0, snapshot_at),
            "quarantine_count": _metric(1, snapshot_at),
            "model_queue_count": _metric(3, snapshot_at),
            "model_queue_oldest_age_seconds": _metric(45, snapshot_at),
            "verified_backup": _metric({"age_seconds": 600, "receipt_sha256": HASH}, snapshot_at),
            "verified_restore": _metric({"age_seconds": 3600, "receipt_sha256": HASH}, snapshot_at),
        },
    }


def normalize(payload, **kwargs):
    return observer.normalize_probe(
        payload, instance_id=INSTANCE, profile="news", sequence=0,
        now=NOW, max_age_seconds=180, window_id="fixture-window", **kwargs,
    )


def test_complete_snapshot_is_valid_and_contains_only_approved_metrics():
    row, snapshot_at, metric_times = normalize(probe())
    assert row["state"] == "observed" and row["coverage"] == "complete"
    assert row["metrics"]["unknown_count"]["value"] == 0
    assert len(metric_times) == len(observer.METRIC_NAMES)
    assert snapshot_at == NOW
    assert set(row) == {
        "schema", "instance_id", "profile", "sequence", "observed_at", "snapshot_at",
        "window_id", "state", "coverage", "metrics", "reason_code",
    }
    assert row["schema"] == "editorial-application-observation-v2"
    assert observer._schema_validator().is_valid(row)


def test_schema_pin_is_independent_of_checkout_line_endings(monkeypatch):
    raw = observer.SCHEMA_PATH.read_bytes()
    crlf = raw.replace(b"\n", b"\r\n")
    assert observer._schema_validator()
    observer._schema_validator.cache_clear()
    monkeypatch.setattr(observer, "SCHEMA_PATH", SimpleNamespace(read_bytes=lambda: crlf))
    assert observer._schema_validator()
    observer._schema_validator.cache_clear()


@pytest.mark.parametrize("metric_name", observer.METRIC_NAMES)
def test_missing_metric_is_unavailable_not_silently_zero(metric_name):
    raw = probe()
    del raw["metrics"][metric_name]
    row, _, _ = normalize(raw)
    assert row["state"] == "invalid_sample"
    assert row["coverage"] == "invalid"
    assert row["metrics"][metric_name]["state"] == "unavailable"
    assert "value" not in row["metrics"][metric_name]


def test_stale_metric_is_partial_and_drops_its_stale_value():
    raw = probe()
    raw["metrics"]["source_lag"] = _metric(
        [{"source_key": "src-0123456789abcdef", "lag_seconds": 0}], "2026-11-29T11:55:00Z",
    )
    row, _, _ = normalize(raw)
    assert row["state"] == "observed" and row["coverage"] == "partial"
    assert row["metrics"]["source_lag"] == {"state": "unavailable", "reason_code": "stale"}


@pytest.mark.parametrize("mutate", [
    lambda raw: raw["metrics"]["pending_count"].update(value=-1),
    lambda raw: raw["metrics"]["unknown_count"].update(value=True),
    lambda raw: raw["metrics"]["reserve_oldest_age_seconds"].update(value=-0.1),
    lambda raw: raw["metrics"]["verified_backup"]["value"].update(receipt_sha256="not-a-hash"),
    lambda raw: raw["metrics"]["source_lag"].update(value=[]),
])
def test_invalid_metric_values_fail_closed(mutate):
    raw = probe()
    mutate(raw)
    row, _, _ = normalize(raw)
    assert row["state"] == "invalid_sample" and row["coverage"] == "invalid"
    assert all(metric["state"] == "unavailable" for metric in row["metrics"].values())
    assert all("value" not in metric for metric in row["metrics"].values())


def test_source_key_must_be_a_nonreversible_stable_token():
    raw = probe()
    raw["metrics"]["source_lag"]["value"][0]["source_key"] = "example-news.ru"
    row, _, _ = normalize(raw)
    assert row["state"] == "invalid_sample"
    assert "example-news.ru" not in json.dumps(row)


@pytest.mark.parametrize("field,value", [("instance_id", "other-instance"), ("profile", "recipes")])
def test_probe_scope_must_match_cli_identity(field, value):
    raw = probe()
    raw[field] = value
    row, saved_at, metric_times = normalize(raw)
    assert row["state"] == "invalid_sample"
    assert row["reason_code"] == "invalid_probe_payload"
    assert saved_at is None and metric_times == {}


@pytest.mark.parametrize("snapshot_at", ["2026-11-29T11:59:00", "not-a-time"])
def test_timezone_missing_or_invalid_snapshot_is_not_accepted(snapshot_at):
    row, _, _ = normalize(probe(snapshot_at))
    assert row["state"] == "invalid_sample"
    assert row["reason_code"] == "invalid_probe_payload"


def test_duplicate_and_out_of_order_snapshot_timestamps_are_invalid():
    first = probe()
    _, first_time, metric_times = normalize(first)
    for second_time in (STAMP, "2026-11-29T11:59:59Z"):
        row, saved_time, _ = normalize(
            probe(second_time), previous_snapshot_at=first_time,
            previous_metric_times=metric_times,
        )
        assert row["state"] == "invalid_sample"
        assert row["reason_code"] == "probe_timestamp_not_monotonic"
        assert saved_time == first_time


def test_metric_timestamp_must_advance_even_when_snapshot_time_advances():
    _, previous, metric_times = normalize(probe())
    raw = probe("2026-11-29T12:00:10Z")
    raw["metrics"]["pending_count"] = _metric(8, STAMP)
    row, saved, _ = normalize(raw, previous_snapshot_at=previous,
                              previous_metric_times=metric_times)
    assert row["state"] == "invalid_sample"
    assert row["reason_code"] == "probe_timestamp_not_monotonic"
    assert saved == previous


def test_unavailable_and_not_applicable_remain_explicit():
    raw = probe()
    raw["metrics"]["verified_restore"] = {"state": "unavailable", "reason_code": "query_failed"}
    raw["metrics"]["reserve_ready_count"] = {"state": "not_applicable", "reason_code": "not_configured"}
    row, _, _ = normalize(raw)
    assert row["coverage"] == "partial"
    assert row["metrics"]["verified_restore"]["reason_code"] == "query_failed"
    assert row["metrics"]["reserve_ready_count"]["state"] == "not_applicable"


def test_unexpected_probe_fields_are_not_persisted():
    raw = {**probe(), "article_body": "private content"}
    row, _, _ = normalize(raw)
    assert row["state"] == "invalid_sample"
    assert "article_body" not in json.dumps(row)


@pytest.mark.parametrize(("status", "expected"), [
    ("probe_timeout", "probe_unavailable"),
    ("probe_unavailable", "probe_unavailable"),
    ("invalid_probe_payload", "invalid_sample"),
])
def test_probe_failure_writes_reasoned_unavailable_metrics(status, expected):
    row = observer.unavailable_observation(
        instance_id=INSTANCE, profile="news", sequence=4, now=NOW,
        window_id="fixture-window", reason=status,
    )
    assert row["state"] == expected
    assert row["coverage"] in {"unavailable", "invalid"}
    assert all(metric["state"] == "unavailable" for metric in row["metrics"].values())


def test_probe_timeout_and_bad_output_discard_stdout_and_diagnostics(monkeypatch):
    class FakeProcess:
        def __init__(self, output, return_code=0, timeout=False):
            self.stdout = BytesIO(output)
            self.return_code = return_code
            self.timeout = timeout

        def wait(self, timeout=None):
            if self.timeout:
                raise observer.subprocess.TimeoutExpired(["synthetic"], timeout, output=b"private")
            return self.return_code

        def kill(self):
            self.timeout = False

    monkeypatch.setattr(observer, "_terminate_probe_tree", lambda process: process.kill())
    monkeypatch.setattr(observer.subprocess, "Popen", lambda *_a, **_kw: FakeProcess(b"private", timeout=True))
    assert observer.run_probe(["synthetic"], 1) == ("probe_timeout", None)

    monkeypatch.setattr(observer.subprocess, "Popen", lambda *_a, **_kw: FakeProcess(b"private", return_code=7))
    assert observer.run_probe(["synthetic"], 1) == ("probe_unavailable", None)

    monkeypatch.setattr(observer.subprocess, "Popen", lambda *_a, **_kw: FakeProcess(b"private output"))
    assert observer.run_probe(["synthetic"], 1) == ("invalid_probe_payload", None)


def test_probe_output_is_bounded(monkeypatch):
    class FakeProcess:
        def __init__(self):
            self.stdout = BytesIO(b"x" * (observer.MAX_PROBE_BYTES + 4096))
            self.killed = False

        def wait(self, timeout=None):
            return 0 if not self.killed else -9

        def kill(self):
            self.killed = True

    process = FakeProcess()
    monkeypatch.setattr(observer, "_terminate_probe_tree", lambda child: child.kill())
    monkeypatch.setattr(observer.subprocess, "Popen", lambda *_a, **_kw: process)
    assert observer.run_probe(["synthetic"], 1) == ("invalid_probe_payload", None)
    assert process.killed


def test_probe_env_does_not_inherit_credentials(monkeypatch):
    expected = json.dumps(probe()).encode()
    captured = {}

    class FakeProcess:
        stdout = BytesIO(expected)
        pid = 999999

        def wait(self, timeout=None):
            return 0

        def kill(self):
            raise AssertionError("probe should not be terminated")

    monkeypatch.setenv("EDITORIAL_TEST_SECRET", "must-not-leak")

    def fake_popen(*_args, **kwargs):
        captured.update(kwargs)
        return FakeProcess()

    monkeypatch.setattr(observer.subprocess, "Popen", fake_popen)
    status, payload = observer.run_probe(["synthetic"], 1)
    assert status == "ok" and payload["profile"] == "news"
    assert "EDITORIAL_TEST_SECRET" not in captured["env"]


def test_probe_timeout_terminates_spawned_child(tmp_path):
    marker = tmp_path / "child-survived-timeout.txt"
    child_code = (
        "import pathlib,time; time.sleep(1.5); "
        f"pathlib.Path({str(marker)!r}).write_text('survived', encoding='utf-8')"
    )
    parent_code = (
        "import subprocess,sys,time; "
        f"subprocess.Popen([sys.executable, '-c', {child_code!r}]); time.sleep(30)"
    )
    status, payload = observer.run_probe([observer.sys.executable, "-c", parent_code], 1)
    assert (status, payload) == ("probe_timeout", None)
    time.sleep(1.8)
    assert not marker.exists()


def test_runner_creates_exclusive_append_only_redacted_journal(tmp_path, monkeypatch):
    output = tmp_path / "metrics.jsonl"
    args = SimpleNamespace(output=output, lock_dir=tmp_path, count=1, period=2, timeout=1, max_age=180,
                           window_id="fixture-window",
                           instance=INSTANCE, profile="news")
    monkeypatch.setattr(observer, "run_probe", lambda *_: ("ok", probe(
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    )))
    observer.observe(["synthetic-read-only-probe"], args)
    first = output.read_text(encoding="utf-8")
    row = json.loads(first)
    assert row["sequence"] == 0 and row["state"] == "observed"
    assert "article" not in first and HASH in first
    with pytest.raises(FileExistsError):
        observer.observe(["synthetic-read-only-probe"], args)
    assert output.read_text(encoding="utf-8") == first
    lock = tmp_path / f".{INSTANCE}.news.fixture-window.application-metrics.lock"
    assert lock.read_text(encoding="ascii") == "status=complete\n"


def test_completed_window_cannot_be_replayed_to_another_output(tmp_path, monkeypatch):
    first_output = tmp_path / "first.jsonl"
    args = SimpleNamespace(output=first_output, lock_dir=tmp_path, count=1,
                           period=2, timeout=1, max_age=180,
                           window_id="fixture-window", instance=INSTANCE, profile="news")
    monkeypatch.setattr(observer, "run_probe", lambda *_: ("ok", probe(
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    )))
    observer.observe(["synthetic-read-only-probe"], args)
    args.output = tmp_path / "second.jsonl"
    with pytest.raises(FileExistsError):
        observer.observe(["synthetic-read-only-probe"], args)
    assert not args.output.exists()


def test_interrupted_window_keeps_lock_for_reconciliation(tmp_path, monkeypatch):
    output = tmp_path / "interrupted.jsonl"
    args = SimpleNamespace(output=output, lock_dir=tmp_path, count=1, period=2, timeout=1, max_age=180,
                           window_id="fixture-window", instance=INSTANCE, profile="news")
    monkeypatch.setattr(observer, "run_probe", lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        observer.observe(["synthetic-read-only-probe"], args)
    lock = tmp_path / f".{INSTANCE}.news.fixture-window.application-metrics.lock"
    assert output.exists()
    assert lock.exists()
    assert lock.read_text(encoding="ascii").startswith("pid=")


def test_same_window_lock_blocks_a_different_output_path(tmp_path):
    output_dir = tmp_path / "another-output-directory"
    output_dir.mkdir()
    output = output_dir / "other.jsonl"
    lock = tmp_path / f".{INSTANCE}.news.fixture-window.application-metrics.lock"
    lock.write_text("pid=123\n", encoding="ascii")
    args = SimpleNamespace(output=output, lock_dir=tmp_path, count=1, period=2, timeout=1,
                           max_age=180, window_id="fixture-window",
                           instance=INSTANCE, profile="news")
    with pytest.raises(FileExistsError):
        observer.observe(["synthetic-read-only-probe"], args)
    assert not output.exists()
    assert lock.read_text(encoding="ascii") == "pid=123\n"


def test_schema_rejects_inconsistent_state_and_coverage():
    row, _, _ = normalize(probe())
    contradictory = json.loads(json.dumps(row))
    contradictory["coverage"] = "partial"
    assert not observer._schema_validator().is_valid(contradictory)
    contradictory = json.loads(json.dumps(row))
    contradictory["state"] = "invalid_sample"
    contradictory["coverage"] = "invalid"
    assert not observer._schema_validator().is_valid(contradictory)
    contradictory = json.loads(json.dumps(row))
    contradictory["coverage"] = "complete"
    contradictory["metrics"]["pending_count"] = {
        "state": "unavailable", "reason_code": "query_failed",
    }
    assert not observer._schema_validator().is_valid(contradictory)


def test_stale_whole_snapshot_drops_every_observed_value():
    old = "2026-11-29T11:55:00Z"
    row, _, _ = normalize(probe(old))
    assert row["state"] == "observed" and row["coverage"] == "partial"
    assert all(metric.get("state") != "observed" for metric in row["metrics"].values())


def test_private_marker_nested_in_metric_is_not_persisted():
    raw = probe()
    raw["metrics"]["pending_count"]["article_text"] = "private-content-marker"
    row, _, _ = normalize(raw)
    assert row["state"] == "invalid_sample"
    assert "private-content-marker" not in json.dumps(row)


def test_schema_pin_detects_local_contract_drift(monkeypatch):
    monkeypatch.setattr(observer, "SCHEMA_SHA256", "0" * 64)
    observer._schema_validator.cache_clear()
    with pytest.raises(ValueError, match="APPLICATION_METRICS_SCHEMA_PIN_MISMATCH"):
        observer._schema_validator()
    observer._schema_validator.cache_clear()
