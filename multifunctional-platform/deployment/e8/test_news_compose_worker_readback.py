"""Keep Compose-worker acceptance read-only after the worker has run."""

import ast
from pathlib import Path


def test_compose_worker_readback_never_runs_prepare_or_dispatch_logic():
    path = Path(__file__).with_name("soak_news_prepare.py")
    module = ast.parse(path.read_text(encoding="utf-8"))
    function = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "read_worker_result")
    calls = {node.func.id for node in ast.walk(function)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    sql_literals = [node.value for node in ast.walk(function)
                    if isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and any(token in node.value.upper() for token in ("SELECT ", "UPDATE ", "INSERT ", "DELETE "))]

    assert not calls.intersection({"prepare_one", "transition_claim", "dispatch_prepared"})
    assert sql_literals and all("SELECT " in statement.upper() for statement in sql_literals)


def test_runner_waits_for_compose_worker_readback_before_replaying_or_pausing():
    runner = Path(__file__).with_name("run_news_model_fixture.sh").read_text(encoding="utf-8")
    readback = runner.index("--worker-readback")
    completed_poll = runner.index('if [[ "$rc" -eq 0 ]]; then break; fi', readback)
    replay = runner.index("Only replay after the Compose worker durably completed", readback)
    pause = runner.index('docker pause "$worker" >"$out/worker-paused.id"', readback)

    assert readback < completed_poll < replay < pause
