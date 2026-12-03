"""Check mixed run scheduling boundaries and profile audit failure paths."""

from soak_controller import SoakError, profile_hour
import pytest

PROFILE = "recipes"
DRAFT = "bd2c3a57-2958-4075-8431-d2969ffe25a1"
PLAN = {
    "instance_id": "e8-recipes",
    "ingestion": {"argv": ["ingest", "{hour}"]},
    "prepare": {"argv": ["prepare", "{profile}", "{hour}"]},
    "prepare_timeout": 10,
    "verify_prepare": {"arguments": ["--draft-id", "{draft_id}"]},
    "dispatch": {
        "settings_root": "/fixture/settings",
        "inbox_dir": "/fixture/inboxes",
        "dsn_file": "/run/secrets/hub",
    },
}


class Record:
    def __init__(self):
        self.rows = []

    def write(self, event, **kwargs):
        self.rows.append((event, kwargs))


def exercise(fail=None, intake=True):
    calls, journal = [], Record()

    def execute(role, argv, timeout):
        calls.append(argv)
        if argv[0] == "ingest":
            return {"profile": PROFILE, "hour": 3, "meets_ingestion_target": intake}
        if argv[0] == "prepare" or argv[1].endswith("soak_verify_recipes.py"):
            return {
                "profile": PROFILE,
                "instance_id": "foreign" if fail == "foreign" else "e8-recipes",
                "hour": 3,
                "state": "ready",
                "draft_id": DRAFT,
                "evidence_sha256": (
                    "0"
                    if argv[1].endswith("soak_verify_recipes.py") and fail == "substituted"
                    else "d"
                )
                * 64,
                "draft_revision": 1,
                "draft_content_sha256": "e" * 64,
                "story_id": "story",
                "material_id": "material",
            }
        if fail == "unknown":
            raise SoakError("E8_COMMAND_OUTCOME_UNKNOWN")
        return {
            "draft_id": DRAFT,
            "routes": {
                route: {
                    "dispatch_id": route,
                    "attempts": 1,
                    "synthetic_readback": True,
                    "snapshot_hash": "c" * 64,
                }
                for route in ("max", "telegram")
            },
        }

    passed = profile_hour(PROFILE, PLAN, 3, "2026-11-27T12:00:00Z", journal, execute)
    return passed, calls, journal.rows


def test_worker_receipts_are_scoped_and_no_unknown_command_is_reissued():
    passed, calls, rows = exercise()
    assert passed and len(calls) == 4 and rows[-1][0] == "synthetic_routes"
    assert calls[0] == ["ingest", "3"]
    assert calls[1] == ["prepare", "recipes", "3"]
    for problem, count in (("unknown", 4), ("foreign", 2), ("substituted", 3)):
        passed, calls, rows = exercise(problem)
        assert not passed and len(calls) == count and rows[-1][0] == "stage_failed"


def test_measurement_miss_does_not_hide_remaining_workload():
    passed, calls, rows = exercise(intake=False)
    assert not passed and len(calls) == 4
    assert rows[-1][0] == "synthetic_routes"


def test_news_russian_requires_no_translation_evidence_before_dispatch():
    plan = {**PLAN, "instance_id": "e8-news"}
    calls, journal = [], Record()

    def execute(role, _argv, _timeout):
        calls.append(role)
        if role is plan["ingestion"]:
            return {"profile": "news", "hour": 3, "meets_ingestion_target": True}
        return {
            "profile": "news",
            "instance_id": "e8-news",
            "hour": 3,
            "state": "ready",
            "verified": True,
            "madlad_enabled": False,
            "translate_calls": 1,
        }

    assert not profile_hour(
        "news", plan, 3, "2026-11-27T12:00:00Z", journal, execute, news_russian=True
    )
    assert calls == [plan["ingestion"], plan["prepare"]]
    assert journal.rows[-1][1]["code"] == "E8_NEWS_RU_PREPARATION_EVIDENCE_REQUIRED"


def test_mismatched_finance_fact_writer_stops_before_model_work():
    plan = {**PLAN, "instance_id": "e8-finance", "fact_writer": {"state_dir": "/fixture"}}
    calls = []

    def execute(role, argv, timeout):
        calls.append(argv)
        if role is plan["ingestion"]:
            return {"profile": "finance", "hour": 3}
        return {"profile": "finance", "instance_id": "other", "hour": 3, "batch_sha256": "a" * 64}

    journal = Record()
    assert not profile_hour("finance", plan, 3, "2026-11-27T12:00:00Z", journal, execute)
    assert len(calls) == 2 and calls[1][-2:] == ["--hour", "3"]
    assert journal.rows[-1][1]["code"] == "E8_FINANCE_FACT_RECEIPT_MISMATCH"


def test_sampler_failure_stops_soak_and_cannot_yield_a_clean_result(monkeypatch):
    import threading
    import soak_controller as controller

    def broken(*_args):
        raise KeyError("synthetic diagnostic")

    for observer, code in ((broken, "KeyError"), (lambda *_args: None, "observer_returned")):
        stop, failures, journal = threading.Event(), threading.Event(), Record()
        monkeypatch.setattr(controller, "observe", observer)
        controller.supervise_observer({}, journal, stop, failures)
        assert stop.is_set() and failures.is_set()
        assert journal.rows == [("observer_stopped_unexpectedly", {"code": code})]


def test_replay_runtime_pins_transitive_profile_code_before_acceptance(monkeypatch):
    import json
    import pytest
    import soak_controller as controller

    expected = controller.verifier_hashes("finance")
    assert {
        "soak_verify_finance",
        "news_review_evidence",
        "finance_store",
        "artifact_store",
    } <= expected.keys()
    assert {"media_video_qa", "trend_selection"} <= controller.verifier_hashes("trend-media").keys()
    assert "recipe_reviewer_worker" in controller.verifier_hashes("recipes")
    role = {"container_id": "isolated-verifier"}
    for replacement in (expected, {**expected, "finance_store": "0" * 64}):

        def installed(argv, replacement=replacement):
            assert argv[1] == role["container_id"] and argv[5:] == sorted(expected)
            return json.dumps(replacement).encode()

        monkeypatch.setattr(controller, "docker", installed)
        if replacement == expected:
            controller.verify_replay_runtime(role, "finance")
        else:
            with pytest.raises(SoakError, match="E8_VERIFIER_CODE_MISMATCH"):
                controller.verify_replay_runtime(role, "finance")


def test_volume_reserve_stops_new_work_before_finance_fact_writer(monkeypatch):
    import soak_controller as controller

    plan = {**PLAN, "fact_writer": {"state_dir": "/fixture"}}
    limits = {"volume": "/fixture", "min_free_volume_bytes": 1000, "min_free_volume_inodes": 12}
    for free_bytes, inodes, reason in ((1000, 11, "INODES"), (999, 12, "BYTES")):
        row = {"volume_available_bytes": free_bytes, "volume_available_inodes": inodes}
        monkeypatch.setattr(controller, "read_sample", lambda path, row=row: row)
        calls, journal = [], Record()

        def intake(role, argv, timeout, calls=calls):
            calls.append(role)
            return {"profile": "finance", "hour": 3}

        assert not profile_hour(
            "finance", plan, 3, "2026-11-27T12:00:00Z", journal, intake, capacity_plan=limits
        )
        assert calls == [plan["ingestion"]]
        assert journal.rows[-1][1]["code"] == f"E8_VOLUME_{reason}_BELOW_RESERVE"
    controller.require_volume_budget(
        limits, {"volume_available_bytes": 1000, "volume_available_inodes": 12}
    )


def test_latency_uses_the_release_probe_and_records_an_over_budget_result(monkeypatch):
    import json
    from pathlib import Path
    import soak_controller as controller

    pin = {"container_id": "a" * 64, "image_id": "sha256:" + "b" * 64, "argv": ["untrusted"]}
    calls = []
    monkeypatch.setattr(controller, "verify_container", lambda role: calls.append(role))
    timing = {"instance_id": "e3-news", "samples": 25, "p95_ms": 2000.001, "within_2s": False}

    def native(argv, timeout, stdin):
        assert argv == [
            "exec",
            "-i",
            pin["container_id"],
            "/opt/venv/bin/python",
            "-",
            "--report-only",
        ]
        assert stdin == Path(controller.__file__).with_name("measure_profile_api.py").read_bytes()
        assert timeout > 52
        return json.dumps(timing).encode()

    monkeypatch.setattr(controller, "docker", native)
    monkeypatch.setattr(
        controller,
        "measure_backlog",
        lambda *args: {
            "job_backlog": 0,
            "route_backlog": 0,
            "repeated_dispatch_attempts": 0,
            "unknown_routes": 0,
        },
    )
    journal = Record()
    plan = {
        "hub_bindings_sha256": "c" * 64,
        "hub_database_scope": "d" * 64,
        "backlog": {"dsn_file": "/test-dsn", "max_jobs": 0, "max_routes": 0},
        "api": pin,
        "instance_id": "e3-news",
    }
    assert not controller.observe_profile("news", plan, journal)
    assert calls == [pin]
    assert journal.rows[-1] == ("api", {"profile": "news", "result": timing})


@pytest.mark.parametrize(
    "status_field",
    [
        {"plan_status": "candidate_only"},
        {},
        {"plan_status": "unknown_future_status"},
        {"plan_status": "accepted"},
    ],
)
def test_news_russian_candidate_plan_stops_before_any_side_effect(
    monkeypatch, tmp_path, capsys, status_field
):
    import json
    import pytest
    import sys
    import soak_controller as controller

    plan_path = tmp_path / "plan.json"
    journal_path = tmp_path / "must-not-be-created.jsonl"
    plan_path.write_text(json.dumps({**status_field, "profiles": {"news": {}}}), encoding="utf-8")
    calls = []

    def forbidden(*_args, **_kwargs):
        calls.append("side_effect")
        raise AssertionError("candidate NEWS RU plan crossed the preflight gate")

    for name in (
        "docker",
        "verify_container",
        "verify_replay_runtime",
        "measure_backlog",
        "measure_control_api",
        "read_sample",
        "supervise_observer",
        "profile_hour",
    ):
        monkeypatch.setattr(controller, name, forbidden)
    monkeypatch.setattr(controller, "Journal", forbidden)
    monkeypatch.setattr(controller.threading, "Thread", forbidden)
    monkeypatch.setattr(controller, "ThreadPoolExecutor", forbidden)

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "soak_controller.py",
            "--plan",
            str(plan_path),
            "--start",
            "2099-01-01T00:00:00Z",
            "--journal",
            str(journal_path),
            "--news-russian",
        ],
    )
    with pytest.raises(SystemExit) as exc:
        controller.main()
    assert exc.value.code == 2
    assert "A22N_CANDIDATE_PLAN_NOT_EXECUTABLE" in capsys.readouterr().err
    assert calls == []
    assert not journal_path.exists()


def test_legacy_mode_refuses_news_plan_before_journal_or_docker(
    monkeypatch, tmp_path, capsys
):
    import json
    import sys
    import soak_controller as controller

    plan_path = tmp_path / "legacy-news-plan.json"
    journal_path = tmp_path / "must-not-be-created.jsonl"
    plan_path.write_text(json.dumps({"profiles": {"news": {}}}), encoding="utf-8")
    calls = []

    def forbidden(*_args, **_kwargs):
        calls.append("side_effect")
        raise AssertionError("legacy NEWS plan crossed the RU-only gate")

    monkeypatch.setattr(controller, "docker", forbidden)
    monkeypatch.setattr(controller, "Journal", forbidden)
    monkeypatch.setattr(controller, "verify_container", forbidden)
    monkeypatch.setattr(controller, "measure_backlog", forbidden)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "soak_controller.py",
            "--plan", str(plan_path),
            "--start", "2099-01-01T00:00:00Z",
            "--journal", str(journal_path),
        ],
    )
    with pytest.raises(SystemExit) as exc:
        controller.main()
    assert exc.value.code == 2
    assert "A22N_NEWS_RUSSIAN_FLAG_REQUIRED" in capsys.readouterr().err
    assert calls == []
    assert not journal_path.exists()
