"""Claim-loop behavior for the S08 container entrypoint."""

import threading

import pytest
from recipe_normalizer_runner import ClaimRequestJournal, RecipeNormalizerRunner
from recipe_normalizer_worker import RecipeWorkerError
from recept_http import ReceptOutcomeUnknown


class FakeClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def post(self, operation, payload):
        self.calls.append((operation, payload))
        return self.replies.pop(0)


class FakeWorker:
    def __init__(self, result=None, on_execute=None):
        self.result = result or {"completion": {"state": "final"}}
        self.on_execute = on_execute
        self.claims = []

    def execute_active_claim(self, claim):
        self.claims.append(claim)
        if self.on_execute:
            self.on_execute()
        return self.result


def active_claim():
    return {"state": "active", "envelope": {"job_id": "job-1"}}


def test_empty_poll_returns_contract_delay_and_starts_new_claim_id():
    client = FakeClient([{"state": "empty", "poll_after_ms": 250}])
    runner = RecipeNormalizerRunner(
        client=client,
        worker=FakeWorker(),
        worker_id="worker-1",
        request_id_factory=lambda: "claim-first",
    )

    result, delay, reuse = runner.run_once()

    assert result is None
    assert delay == 250
    assert not reuse
    assert client.calls[0][1] == {
        "request_id": "claim-first",
        "task_types": ["normalize"],
        "lease_seconds": 60,
    }


def test_activating_claim_reuses_same_request_id_until_active():
    client = FakeClient(
        [
            {
                "state": "activating",
                "job_id": "job-1",
                "binding_id": "bind-1",
                "poll_after_ms": 100,
            },
            active_claim(),
        ]
    )
    stop = threading.Event()
    worker = FakeWorker(on_execute=stop.set)
    ids = iter(["claim-stable", "claim-next"])
    runner = RecipeNormalizerRunner(
        client=client,
        worker=worker,
        worker_id="worker-1",
        request_id_factory=lambda: next(ids),
        wait=lambda _seconds: None,
    )

    runner.run_forever(stop)

    assert [call[1]["request_id"] for call in client.calls] == [
        "claim-stable",
        "claim-stable",
    ]
    assert len(worker.claims) == 1


def test_pending_c04_barrier_is_observed_without_recompletion():
    client = FakeClient(
        [
            active_claim(),
            {"state": "found", "job": {"state": "finishing", "result_id": "result-1"}},
            {"state": "found", "job": {"state": "succeeded", "result_id": "result-1"}},
        ]
    )
    worker = FakeWorker(
        result={"completion": {"state": "pending_barrier", "result_id": "result-1"}}
    )
    waits = []
    runner = RecipeNormalizerRunner(
        client=client,
        worker=worker,
        worker_id="worker-1",
        wait=waits.append,
    )

    result, delay, reuse = runner.run_once("claim-1")

    assert result["completion"]["state"] == "pending_barrier"
    assert delay == 0
    assert not reuse
    assert waits == [0.5]
    assert [call[0] for call in client.calls] == ["jobs.claim", "jobs.inspect", "jobs.inspect"]


def test_invalid_lease_is_rejected():
    with pytest.raises(RecipeWorkerError, match="WORKER_LEASE_INVALID"):
        RecipeNormalizerRunner(
            client=FakeClient([]), worker=FakeWorker(), worker_id="worker-1", lease_seconds=301
        )


def test_lost_claim_ack_replays_same_durable_request_after_restart(tmp_path):
    journal_path = tmp_path / "state" / "claim.json"
    journal = ClaimRequestJournal(journal_path)

    class LostAckClient:
        def post(self, operation, payload):
            assert operation == "jobs.claim"
            assert payload["request_id"] == "claim-durable"
            raise ReceptOutcomeUnknown("jobs.claim")

    first_runner = RecipeNormalizerRunner(
        client=LostAckClient(),
        worker=FakeWorker(),
        worker_id="worker-1",
        request_id_factory=lambda: "claim-durable",
        journal=journal,
    )
    with pytest.raises(ReceptOutcomeUnknown):
        first_runner.run_forever(threading.Event())
    assert journal.load() == "claim-durable"

    stop = threading.Event()
    client = FakeClient([active_claim()])
    worker = FakeWorker(on_execute=stop.set)
    recovered_runner = RecipeNormalizerRunner(
        client=client,
        worker=worker,
        worker_id="worker-1",
        request_id_factory=lambda: (_ for _ in ()).throw(AssertionError("new claim ID")),
        journal=ClaimRequestJournal(journal_path),
    )

    recovered_runner.run_forever(stop)

    assert client.calls[0][1]["request_id"] == "claim-durable"
    assert ClaimRequestJournal(journal_path).load() is None


def test_corrupt_claim_journal_fails_closed(tmp_path):
    path = tmp_path / "claim.json"
    path.write_text("not-json", encoding="utf-8")
    with pytest.raises(RecipeWorkerError, match="CLAIM_JOURNAL_INVALID"):
        ClaimRequestJournal(path).load()
