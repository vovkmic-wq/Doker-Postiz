"""Static release guard for the only accepted E1 application wheel."""

from pathlib import Path


ROOT = Path(__file__).parent
EXPECTED_SHA256 = "95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446"
EXPECTED_WHEEL = "max_postiz_agent-0.15.28-py3-none-any.whl"


def test_dockerfile_pins_exact_01528_wheel_bytes_and_metadata():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert EXPECTED_SHA256 in dockerfile
    assert EXPECTED_WHEEL in dockerfile
    assert "sha256sum --check -" in dockerfile
    assert "/opt/venv/bin/python -m pip install --no-deps --no-index" in dockerfile
    assert "m.version('max-postiz-agent') == '0.15.28'" in dockerfile
    assert "max_postiz_agent-0.15.18" not in dockerfile
