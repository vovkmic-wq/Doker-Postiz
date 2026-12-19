"""Keep worker mirror/replay checks exact and inference-free."""

import ast
from pathlib import Path


def test_replay_helper_fences_to_synthetic_worker_and_rejects_any_model_call():
    path = Path(__file__).with_name("soak_news_worker_replay.py")
    module = ast.parse(path.read_text(encoding="utf-8"))
    function = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "replay")
    names = {node.id for node in ast.walk(function) if isinstance(node, ast.Name)}
    assert {"prepare_one", "NoInference", "read_claim"}.issubset(names)
    assert "dispatch_prepared" not in names and "send" not in names
    source = path.read_text(encoding="utf-8")
    assert 'os.environ.get("E8_SYNTHETIC_TRANSPORT") != "1"' in source
    assert 'raise ValueError("SOAK_NEWS_REPLAY_UNEXPECTED_MODEL_CALL")' in source
    assert 'before != after' in source
