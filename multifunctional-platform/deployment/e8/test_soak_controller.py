"""Check mixed run scheduling boundaries and profile audit failure paths."""


from soak_controller import SoakError, profile_hour

PROFILE = "recipes"
DRAFT = "bd2c3a57-2958-4075-8431-d2969ffe25a1"
PLAN = {"instance_id": "e8-recipes", "ingestion": {"argv": ["ingest", "{hour}"]},
        "prepare": {"argv": ["prepare", "{profile}", "{hour}"]}, "prepare_timeout": 10, "verify_prepare": {"arguments": ["--draft-id", "{draft_id}"]},
        "dispatch": {"settings_root": "/fixture/settings", "inbox_dir": "/fixture/inboxes", "dsn_file": "/run/secrets/hub"}}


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
            return {"profile": PROFILE, "instance_id": "foreign" if fail=="foreign" else "e8-recipes",
                    "hour": 3, "state": "ready", "draft_id": DRAFT, "evidence_sha256": ("0" if argv[1].endswith("soak_verify_recipes.py") and fail == "substituted" else "d") * 64,
                    "draft_revision":1,"draft_content_sha256":"e"*64,"story_id":"story","material_id":"material"}
        if fail == "unknown":
            raise SoakError("E8_COMMAND_OUTCOME_UNKNOWN")
        return {"draft_id": DRAFT, "routes": {
            route: {"dispatch_id": route, "attempts": 1, "synthetic_readback": True, "snapshot_hash": "c"*64}
            for route in ("max", "telegram")}}
    passed = profile_hour(PROFILE, PLAN, 3, "2026-11-27T12:00:00Z", journal, execute)
    return passed, calls, journal.rows


def test_worker_receipts_are_scoped_and_no_unknown_command_is_reissued():
    passed, calls, rows = exercise()
    assert passed and len(calls) == 4 and rows[-1][0] == "synthetic_routes"
    assert calls[0] == ["ingest","3"]
    assert calls[1] == ["prepare","recipes","3"]
    for problem, count in (("unknown", 4), ("foreign", 2), ("substituted", 3)):
        passed, calls, rows = exercise(problem)
        assert not passed and len(calls) == count and rows[-1][0] == "stage_failed"


def test_measurement_miss_does_not_hide_remaining_workload():
    passed, calls, rows = exercise(intake=False)
    assert not passed and len(calls) == 4
    assert rows[-1][0] == "synthetic_routes"
