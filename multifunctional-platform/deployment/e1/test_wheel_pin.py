"""Static release guard for the only accepted E1 application wheel."""

from pathlib import Path
import re

import pytest


ROOT = Path(__file__).parent
EXPECTED_SHA256 = "95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446"
EXPECTED_WHEEL = "max_postiz_agent-0.15.28-py3-none-any.whl"
EXPECTED_INSTRUCTIONS = ["ARG", "FROM", "USER", "COPY", "RUN", "ENV", "USER", "ENTRYPOINT", "CMD"]
EXPECTED_RUN = """cd /tmp/editorial-wheel
&& printf '%s  %s\\n' '95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446' 'max_postiz_agent-0.15.28-py3-none-any.whl' | sha256sum --check -
&& /opt/venv/bin/python -m pip install --no-deps --no-index ./max_postiz_agent-0.15.28-py3-none-any.whl
&& /opt/venv/bin/python -m pip check
&& /opt/venv/bin/python -c "import importlib.metadata as m, max_postiz_agent as p; assert p.__version__ == '0.15.28'; assert m.version('max-postiz-agent') == '0.15.28'"
&& rm -r /tmp/editorial-wheel"""


def _dockerfile_instructions(dockerfile: str) -> list[tuple[str, str]]:
    """Parse Dockerfile logical instructions, ignoring comments and blank lines."""
    logical_text = re.sub(r"\\\s*\n\s*", " ", dockerfile)
    instructions = []
    for line in logical_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = re.match(r"([A-Za-z]+)\s+(.*)", stripped)
        if not match:
            raise ValueError("unrecognized Dockerfile instruction")
        instructions.append((match.group(1).upper(), " ".join(match.group(2).split())))
    return instructions


def _validate_e1_dockerfile(dockerfile: str) -> None:
    """Fail closed when the E1 Dockerfile gains an unreviewed build input or command."""
    if re.search(r"(?im)^\s*#\s*(?:syntax|escape)\s*=", dockerfile):
        raise ValueError("Dockerfile parser directives are not allowed by the reviewed allowlist")
    instructions = _dockerfile_instructions(dockerfile)
    if [name for name, _ in instructions] != EXPECTED_INSTRUCTIONS:
        raise ValueError("Dockerfile instruction sequence differs from reviewed allowlist")

    expected_arguments = {
        "ARG": ["EDITORIAL_BASE"],
        "FROM": ["${EDITORIAL_BASE}"],
        "USER": ["root", "10001:10001"],
        "COPY": ["wheel/ /tmp/editorial-wheel/"],
        "ENV": ["PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp"],
        "ENTRYPOINT": ['["/opt/venv/bin/editorial-agent"]'],
        "CMD": ['["--help"]'],
    }
    for name, expected in expected_arguments.items():
        actual = [argument for instruction, argument in instructions if instruction == name]
        if actual != expected:
            raise ValueError(f"Dockerfile {name} arguments differ from reviewed allowlist")

    run_arguments = [argument for name, argument in instructions if name == "RUN"]
    if run_arguments != [" ".join(EXPECTED_RUN.split())]:
        raise ValueError("Dockerfile RUN command differs from reviewed allowlist")


def test_dockerfile_pins_exact_01528_wheel_bytes_and_metadata():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    _validate_e1_dockerfile(dockerfile)

    assert EXPECTED_SHA256 in dockerfile
    assert EXPECTED_WHEEL in dockerfile
    assert "sha256sum --check -" in dockerfile
    assert "m.version('max-postiz-agent') == '0.15.28'" in dockerfile
    assert "max_postiz_agent-0.15.18" not in dockerfile


@pytest.mark.parametrize(
    "mutation",
    [
        lambda text: text + "\nADD . /tmp/source\n",
        lambda text: text + "\ncopy . /tmp/source\n",
        lambda text: text.replace(
            "COPY wheel/ /tmp/editorial-wheel/",
            "COPY wheel/ /tmp/editorial-wheel/\nRUN --mount=type=bind,source=src,target=/legacy python -m pip --disable-pip-version-check install /tmp/source",
        ),
        lambda text: text.replace(
            "pip install --no-deps --no-index",
            "--mount=type=bind,source=src,target=/legacy python -m pip --disable-pip-version-check install --no-deps --no-index",
        ),
        lambda text: text.replace("./max_postiz_agent-0.15.28-py3-none-any.whl", "/untrusted/source"),
        lambda text: "# syntax=docker/dockerfile:1-labs\n" + text,
    ],
    ids=["add", "lowercase-copy", "buildkit-mount-run", "mount-and-pip-options", "wrong-install-source", "frontend-directive"],
)
def test_unreviewed_dockerfile_build_inputs_and_install_routes_fail_closed(mutation):
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")

    with pytest.raises(ValueError):
        _validate_e1_dockerfile(mutation(dockerfile))
