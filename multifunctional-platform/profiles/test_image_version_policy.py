"""Repository-wide guard against building platform images on old app code."""

from pathlib import Path


PLATFORM_ROOT = Path(__file__).parents[1]
VERSION_GUARD = (
    "importlib.metadata as m, max_postiz_agent as p; "
    "assert p.__version__ == '0.15.28'; "
    "assert m.version('max-postiz-agent') == '0.15.28'"
)


def test_every_platform_image_uses_or_installs_exact_application_01528():
    dockerfiles = sorted(
        path for path in PLATFORM_ROOT.rglob("Dockerfile*")
        if not path.name.endswith(".dockerignore")
    )
    assert dockerfiles

    for dockerfile in dockerfiles:
        text = dockerfile.read_text(encoding="utf-8")
        if dockerfile == PLATFORM_ROOT / "deployment" / "e1" / "Dockerfile":
            assert "max_postiz_agent-0.15.28-py3-none-any.whl" in text
            assert "95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446" in text
            assert "m.version('max-postiz-agent') == '0.15.28'" in text
            continue

        assert VERSION_GUARD in text, dockerfile.relative_to(PLATFORM_ROOT)
        assert text.index(VERSION_GUARD) < text.index("COPY "), dockerfile.relative_to(PLATFORM_ROOT)
