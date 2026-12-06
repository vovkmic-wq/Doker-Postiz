"""Keep Compose-worker acceptance read-only after the worker has run."""

import ast
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace
import time
from uuid import uuid4

import pytest


@pytest.fixture(autouse=True)
def add_news_profiles_to_import_path(monkeypatch):
    """Mirror the profiles import path used by the NEWS fixture container."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "profiles"))


def test_compose_worker_readback_never_runs_prepare_or_dispatch_logic():
    path = Path(__file__).with_name("soak_news_prepare.py")
    module = ast.parse(path.read_text(encoding="utf-8"))
    function = next(
        node
        for node in module.body
        if isinstance(node, ast.FunctionDef) and node.name == "read_worker_result"
    )
    calls = {
        node.func.id
        for node in ast.walk(function)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    sql_literals = [
        node.value
        for node in ast.walk(function)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and any(
            token in node.value.upper() for token in ("SELECT ", "UPDATE ", "INSERT ", "DELETE ")
        )
    ]

    assert not calls.intersection({"prepare_one", "transition_claim", "dispatch_prepared"})
    assert sql_literals and all("SELECT " in statement.upper() for statement in sql_literals)


def test_runner_waits_for_compose_worker_readback_before_replaying_or_pausing():
    runner = Path(__file__).with_name("run_news_model_fixture.sh").read_text(encoding="utf-8")
    readback = runner.index("--worker-readback")
    completed_poll = runner.index("|| exit $?", readback)
    replay = runner.index("Only replay after the Compose worker durably completed", readback)
    replay_exec = runner.index('docker exec -i "$worker" /opt/venv/bin/python -', replay)
    replay_source = runner.index('<"$code/deployment/e8/soak_news_worker_replay.py"', replay_exec)
    pause = runner.index('docker pause "$worker" >"$out/worker-paused-after-replay.id"', readback)

    assert readback < completed_poll < replay < replay_exec < replay_source < pause
    assert "--worker-wait-seconds 3600" in runner[readback:completed_poll]
    dispatch_start = runner.index("python /code/deployment/e8/soak_dispatch.py", completed_poll)
    assert pause < dispatch_start
    assert '--database-scope "$hub_database_scope"' in runner[dispatch_start:]
    cleanup = runner.index("trap on_exit EXIT")
    gate = runner.index(
        'python3 "$code/deployment/e8/a22n_execution_gate.py" --news-russian || exit $?'
    )
    pinned_images = runner.index(
        'mapfile -t image_pins < <(python3 "$code/deployment/e8/a22n_runtime_image_pin.py"'
    )
    archive_verify = runner.index("--verify-archive")
    lock_router_id = runner.index(
        'test "$(docker image inspect -f \'{{.Id}}\' "$A22N_LLAMA_ROUTER_IMAGE")" = "$A22N_LLAMA_ROUTER_ID"'
    )
    tag_aliases = runner.index('docker image tag "$editor" "$EDITORIAL_BASE"')
    config = runner.index("dc config --quiet")
    startup = runner.index(
        'if [[ "$variant" == news-russian ]]; then dc up -d --no-build; else dc start; fi'
    )
    run_branch = runner.index('elif [[ "$phase" == run ]]; then')
    db_preflight = runner.index('db=$(cat "$out/db.id")', run_branch)
    identity = runner.index('test "$(docker inspect -f', db_preflight)
    setup_trap = runner.index("trap on_setup_exit EXIT")
    setup = runner.index('if [[ "$phase" == setup ]]; then\n    mkdir "$out"')
    marker = runner.index("setup_created_out=1", setup)
    first_network = runner.index("docker network create --internal --subnet")
    first_db_container = runner.index("docker run -d --pull never")
    first_seed = runner.index("seed_news_model_acceptance.py")
    assert setup_trap < setup < marker
    assert gate < runner.index('bundle=$(realpath "$2")')
    assert gate < setup and gate < run_branch
    assert pinned_images < archive_verify < setup < first_network < first_db_container < first_seed
    assert db_preflight < identity < cleanup
    assert archive_verify < tag_aliases < lock_router_id < config < startup
    assert '"${#image_pins[@]}" -eq 6' in runner
    assert (
        'test "$(docker image inspect -f \'{{.Id}}\' "$NEWS_PREPARE_IMAGE")" = "$A22N_NEWS_PREPARE_ID"'
        in runner
    )
    assert (
        'test "$(docker image inspect -f \'{{.Id}}\' "$MODEL_GATEWAY_IMAGE")" = "$A22N_MODEL_GATEWAY_ID"'
        in runner
    )
    assert "dc build" not in runner and "dc pull" not in runner and "docker pull" not in runner
    assert "else dc start; fi" in runner
    cleanup_body = runner[runner.index("cleanup() {") : runner.index("on_exit() {")]
    assert cleanup_body.index("capture_news_attempts") < cleanup_body.index('docker rm -f "$db"')
    snapshot = runner[
        runner.index("capture_news_attempts() {") : runner.index("capture_container_metrics() {")
    ]
    assert "prepare_claim_events" in snapshot
    assert "payload" not in snapshot and "SELECT *" not in snapshot
    assert 'mv -T "$out/news-attempts.csv.part" "$out/news-attempts.csv"' in snapshot
    assert (
        'if [[ "$status" -eq 0 ]]; then exit 0; fi\n    if [[ "$setup_created_out" -eq 1 ]]; then'
        in runner
    )
    assert '[[ "$setup_created_out" -eq 1 ]]' in runner
    assert 'project="e8-${profile}-$(openssl rand -hex 12)"' in runner


def test_news_russian_runner_uses_shared_gate_before_any_phase_side_effect():
    runner = Path(__file__).with_name("run_news_model_fixture.sh").read_text(encoding="utf-8")
    gate = runner.index(
        'python3 "$code/deployment/e8/a22n_execution_gate.py" --news-russian || exit $?'
    )
    first_phase = min(
        runner.index('if [[ "$phase" == setup ]]; then'),
        runner.index('elif [[ "$phase" == run ]]; then'),
    )
    effects = [
        runner.index('bundle=$(realpath "$2")'),
        runner.index('mkdir "$out"'),
        runner.index("docker network create"),
        runner.index("docker run -d --pull never"),
        runner.index("openssl rand -hex 32"),
    ]
    assert (
        'if [[ "$variant" == news-russian ]]; then\n    python3 "$code/deployment/e8/a22n_execution_gate.py" --news-russian || exit $?'
        in runner
    )
    assert gate < first_phase
    assert all(gate < effect for effect in effects)


def test_observer_rejects_an_unbound_hub_before_opening_any_database(tmp_path, monkeypatch, capsys):
    import sys
    import soak_news_prepare

    permit = tmp_path / "permit.json"
    permit.write_text(
        json.dumps(
            {
                "scope": "synthetic-news-prepare",
                "instance": "e8-news-test",
                "revision": "sha256:" + "a" * 64,
                "start": 1795694400,
                "hours": 1,
            }
        ),
        encoding="utf-8",
    )
    missing = str(tmp_path / "must-not-open")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "soak_news_prepare.py",
            "--russian-worker",
            "--worker-readback",
            "--start",
            "1795694400",
            "--hour",
            "0",
            "--root",
            missing,
            "--dsn-file",
            missing,
            "--inbox-dir",
            missing,
            "--control-dsn-file",
            missing,
            "--events-dsn-file",
            missing,
            "--permit-file",
            str(permit),
            "--journal",
            missing,
        ],
    )
    assert soak_news_prepare.main() == 1
    assert json.loads(capsys.readouterr().out) == {
        "state": "failed",
        "code": "SOAK_NEWS_HUB_DATABASE_SCOPE_REQUIRED",
    }


@pytest.mark.parametrize(
    ("states", "wait_seconds", "error", "sleeps"),
    [
        ([None, "claimed", "model_started", "completed"], 8, None, [2, 2, 2]),
        (["model_started", None], 1, "CLAIM_NOT_COMPLETED", [1]),
        (["blocked_unknown"], 8, "BLOCKED_UNKNOWN", []),
        (["review_required"], 8, "REVIEW_REQUIRED", []),
        (["foreign_revision"], 8, "PROFILE_REVISION_CHANGED", []),
        (["completed"], 0, None, []),
    ],
)
def test_observer_waits_only_for_pending_exact_claims(
    monkeypatch, states, wait_seconds, error, sleeps
):
    import news_prepare_claims
    import soak_news_prepare

    calls = iter(states)
    elapsed = []
    events = SimpleNamespace(transaction=nullcontext, execute=lambda sql: None)

    def read_claim(connection, *, instance_id, observation_id):
        assert connection is events
        assert (instance_id, observation_id) == ("e8-news-test", "observation-1")
        state = next(calls)
        if state is None:
            return None
        return {
            "state": state,
            "profile_revision": "foreign" if state == "foreign_revision" else "rev",
        }

    monkeypatch.setattr(news_prepare_claims, "read_claim", read_claim)
    monkeypatch.setattr(
        soak_news_prepare,
        "time",
        SimpleNamespace(
            monotonic=lambda: sum(elapsed),
            sleep=elapsed.append,
        ),
    )
    raises = pytest.raises(ValueError, match=error) if error else nullcontext()
    with raises:
        soak_news_prepare.wait_for_worker_claim(
            events,
            instance="e8-news-test",
            revision="rev",
            observation_id="observation-1",
            wait_seconds=wait_seconds,
        )
    assert elapsed == sleeps


def test_observer_reads_durable_unknown_from_an_independent_postgres_transaction():
    import psycopg
    from news_prepare_claims import begin_claim, read_claim, transition_claim
    from news_store import initialize
    from registry import validate_disposable_test_database
    from soak_news_prepare import wait_for_worker_claim

    dsn = os.environ.get("EDITORIAL_NEWS_TEST_DSN")
    if not dsn or not dsn.strip():
        pytest.skip("isolated NEWS claims PostgreSQL unavailable")
    identity = validate_disposable_test_database(
        dsn,
        disposable_marker=os.environ.get("EDITORIAL_CONTROL_TEST_DISPOSABLE", ""),
    )
    if identity["dbname"] != "editorial_news_claims_test":
        pytest.skip("dedicated editorial_news_claims_test database required")
    instance = "news-wait-" + uuid4().hex[:8]
    revision = "sha256:" + "a" * 64
    scope = {"instance_id": instance, "observation_id": "test-observation"}
    with psycopg.connect(dsn) as admin:
        initialize(admin)

    def writer():
        with psycopg.connect(dsn) as connection:
            claim = begin_claim(
                connection, profile_revision=revision, evidence_sha256="b" * 64, **scope
            )
            assert claim["created"] is True
            time.sleep(0.1)
            transition_claim(
                connection,
                claim_id=claim["claim_id"],
                expected_state="claimed",
                state="blocked_unknown",
                **scope,
            )
            return claim["claim_id"]

    with ThreadPoolExecutor(max_workers=1) as pool, psycopg.connect(dsn) as observer:
        observer.read_only = True
        pending = pool.submit(writer)
        with pytest.raises(ValueError, match="SOAK_NEWS_COMPOSE_WORKER_BLOCKED_UNKNOWN"):
            wait_for_worker_claim(
                observer,
                instance=instance,
                revision=revision,
                observation_id=scope["observation_id"],
                wait_seconds=8,
            )
        record = read_claim(observer, **scope)
        assert record["state"] == "blocked_unknown" and record["claim_id"] == pending.result()
        assert record["profile_revision"] == revision
        assert observer.execute("SHOW transaction_read_only").fetchone() == ("on",)
        assert observer.execute(
            "SELECT count(*) FROM editorial_news.prepare_claim_events WHERE instance_id=%s",
            (instance,),
        ).fetchone() == (2,)


def _language_receipt(
    root, *, model, language="ru", confidence=0.99, reason="RU_CONFIRMED", response_result=None
):
    from news_model_editor import _language_prompt
    from max_postiz_agent.config import fingerprint

    context = {
        "expected_language": "ru",
        "parser_signal": "ru",
        "title": "Тестовая новость",
        "text": "Это русский синтетический материал для проверки. " * 4,
    }
    result = {"language": language, "confidence": confidence, "reason_code": reason}
    text = json.dumps(
        response_result if response_result is not None else result, ensure_ascii=False
    )
    ident = str(uuid4())
    directory = f"data/opencode-requests/{ident}"
    request_dir = root / directory
    request_dir.mkdir(parents=True)
    prompt = _language_prompt(context)
    prompt_sha = sha256(prompt.encode()).hexdigest()
    session_id = "sesSynthetic123"
    created_raw = json.dumps({"data": {"id": session_id}}).encode()
    response_raw = json.dumps({"data": {"session_id": session_id, "text": text}}).encode()
    file_objects = {
        "intent.json": {
            "contract": "opencode-request-v1",
            "id": ident,
            "created_at": 10.0,
            "transport": "session",
            "model": {"providerID": "proxmox", "id": model},
            "prompt": prompt,
            "prompt_sha256": prompt_sha,
        },
        "session.json": {"session_id": session_id, "bound_at": 11.0, "prompt_sha256": prompt_sha},
        "create.json": {
            "status_code": 201,
            "received_at": 12.0,
            "body_sha256": sha256(created_raw).hexdigest(),
            "body_bytes": len(created_raw),
            "prompt_sha256": prompt_sha,
            "session_id": None,
        },
        "response.json": {
            "status_code": 200,
            "received_at": 13.0,
            "body_sha256": sha256(response_raw).hexdigest(),
            "body_bytes": len(response_raw),
            "prompt_sha256": prompt_sha,
            "session_id": session_id,
        },
        "validated.json": {
            "session_id": session_id,
            "validated_at": 14.0,
            "prompt_sha256": prompt_sha,
            "text_sha256": sha256(text.encode()).hexdigest(),
            "text_bytes": len(text.encode()),
        },
    }
    for name, value in file_objects.items():
        (request_dir / name).write_text(
            json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    (request_dir / "create.raw").write_bytes(created_raw)
    (request_dir / "response.raw").write_bytes(response_raw)
    file_hashes = {
        path.name: sha256(path.read_bytes()).hexdigest() for path in request_dir.iterdir()
    }
    receipt = {
        **result,
        "model": f"proxmox/{model}",
        "context_sha256": fingerprint(context),
        "result_sha256": fingerprint(result),
        "native_completion": {
            "contract": "opencode-completed-generation-v1",
            "directory": directory,
            "prompt_sha256": prompt_sha,
            "text_sha256": sha256(text.encode()).hexdigest(),
            "files": file_hashes,
        },
    }
    return context, receipt


class _ReceiptEvents:
    def __init__(self, receipts, scope=("e8-news-test", "obs-1", "claim-1")):
        self.rows = [(json.dumps({"receipt": row}),) for row in receipts]
        self.scope = scope

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, statement, parameters):
        self.statement = statement
        self.parameters = parameters
        assert "event_type='language_check'" in statement
        assert all(
            f"{column}=%s" in statement for column in ("instance_id", "observation_id", "claim_id")
        )
        if parameters != self.scope:
            self.rows = []

    def fetchall(self):
        return self.rows


def test_readback_replays_both_language_receipts_from_exact_native_traces(tmp_path):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    item = SimpleNamespace(
        language=context["parser_signal"], title=context["title"], text=context["text"]
    )

    assert verify_language_receipts(
        tmp_path,
        _ReceiptEvents([qwen, ministral]),
        instance="e8-news-test",
        observation_id="obs-1",
        claim_id="claim-1",
        item=item,
    ) == ["language", "language_review"]


def test_readback_queries_receipts_with_exact_instance_observation_and_claim(tmp_path):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    item = SimpleNamespace(
        language=context["parser_signal"], title=context["title"], text=context["text"]
    )
    events = _ReceiptEvents([qwen, ministral])

    verify_language_receipts(
        tmp_path,
        events,
        instance="e8-news-test",
        observation_id="obs-1",
        claim_id="claim-1",
        item=item,
    )

    assert events.parameters == ("e8-news-test", "obs-1", "claim-1")


@pytest.mark.parametrize(
    "scope",
    [
        ("neighbor", "obs-1", "claim-1"),
        ("e8-news-test", "other-observation", "claim-1"),
        ("e8-news-test", "obs-1", "other-claim"),
    ],
)
def test_readback_rejects_receipts_outside_exact_scope(tmp_path, scope):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    item = SimpleNamespace(
        language=context["parser_signal"], title=context["title"], text=context["text"]
    )

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_RECEIPT_INVALID"):
        verify_language_receipts(
            tmp_path,
            _ReceiptEvents([qwen, ministral], scope=scope),
            instance="e8-news-test",
            observation_id="obs-1",
            claim_id="claim-1",
            item=item,
        )


@pytest.mark.parametrize(
    "receipt_models",
    [
        ["qwen35-9b"],
        ["qwen35-9b", "qwen35-9b"],
    ],
)
def test_readback_rejects_missing_or_duplicate_language_model_receipts(tmp_path, receipt_models):
    from soak_news_prepare import verify_language_receipts

    context = None
    receipts = []
    for model in receipt_models:
        context, receipt = _language_receipt(tmp_path, model=model)
        receipts.append(receipt)
    item = SimpleNamespace(
        language=context["parser_signal"], title=context["title"], text=context["text"]
    )

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_RECEIPT_INVALID"):
        verify_language_receipts(
            tmp_path,
            _ReceiptEvents(receipts),
            instance="e8-news-test",
            observation_id="obs-1",
            claim_id="claim-1",
            item=item,
        )


def test_readback_rejects_native_result_that_differs_from_recorded_language_receipt(tmp_path):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(
        tmp_path,
        model="qwen35-9b",
        response_result={"language": "non_ru", "confidence": 0.99, "reason_code": "NON_RUSSIAN"},
    )
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    item = SimpleNamespace(
        language=context["parser_signal"], title=context["title"], text=context["text"]
    )

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_DECISION_INVALID"):
        verify_language_receipts(
            tmp_path,
            _ReceiptEvents([qwen, ministral]),
            instance="e8-news-test",
            observation_id="obs-1",
            claim_id="claim-1",
            item=item,
        )


def test_readback_binds_receipts_to_exact_instance_observation_and_claim(tmp_path):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    item = SimpleNamespace(
        language=context["parser_signal"], title=context["title"], text=context["text"]
    )

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_RECEIPT_INVALID"):
        verify_language_receipts(
            tmp_path,
            _ReceiptEvents([qwen, ministral], scope=("neighbor", "obs-1", "claim-1")),
            instance="e8-news-test",
            observation_id="obs-1",
            claim_id="claim-1",
            item=item,
        )


def test_readback_rejects_mutated_native_trace_after_receipt_was_recorded(tmp_path):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    trace = tmp_path / qwen["native_completion"]["directory"] / "response.raw"
    trace.write_bytes(trace.read_bytes() + b" ")
    item = SimpleNamespace(
        language=context["parser_signal"], title=context["title"], text=context["text"]
    )

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_TRACE_INVALID"):
        verify_language_receipts(
            tmp_path,
            _ReceiptEvents([qwen, ministral]),
            instance="e8-news-test",
            observation_id="obs-1",
            claim_id="claim-1",
            item=item,
        )


def test_readback_rejects_inconsistent_native_prompt_hash_even_if_file_hash_is_updated(tmp_path):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    trace = tmp_path / qwen["native_completion"]["directory"] / "session.json"
    value = json.loads(trace.read_text(encoding="utf-8"))
    value["prompt_sha256"] = "0" * 64
    trace.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    qwen["native_completion"]["files"]["session.json"] = sha256(trace.read_bytes()).hexdigest()
    item = SimpleNamespace(
        language=context["parser_signal"], title=context["title"], text=context["text"]
    )

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_TRACE_INVALID"):
        verify_language_receipts(
            tmp_path,
            _ReceiptEvents([qwen, ministral]),
            instance="e8-news-test",
            observation_id="obs-1",
            claim_id="claim-1",
            item=item,
        )


@pytest.mark.parametrize(
    ("filename", "key", "value"),
    [
        ("response.json", "status_code", 201),
        ("response.json", "body_sha256", "0" * 64),
        ("create.json", "body_bytes", 1),
    ],
)
def test_readback_rejects_native_transport_metadata_mismatch(tmp_path, filename, key, value):
    from soak_news_prepare import verify_language_receipts

    context, qwen = _language_receipt(tmp_path, model="qwen35-9b")
    _, ministral = _language_receipt(tmp_path, model="qwen25-coder-7b")
    trace = tmp_path / qwen["native_completion"]["directory"] / filename
    metadata = json.loads(trace.read_text(encoding="utf-8"))
    metadata[key] = value
    trace.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    qwen["native_completion"]["files"][filename] = sha256(trace.read_bytes()).hexdigest()
    item = SimpleNamespace(
        language=context["parser_signal"], title=context["title"], text=context["text"]
    )

    with pytest.raises(ValueError, match="SOAK_NEWS_LANGUAGE_TRACE_INVALID"):
        verify_language_receipts(
            tmp_path,
            _ReceiptEvents([qwen, ministral]),
            instance="e8-news-test",
            observation_id="obs-1",
            claim_id="claim-1",
            item=item,
        )
