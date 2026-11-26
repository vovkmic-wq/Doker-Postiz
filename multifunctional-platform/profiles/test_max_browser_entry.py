"""S23 runtime wiring tests use fake peers and never invoke native Send."""

import hashlib
import json
from pathlib import Path

from fastapi.testclient import TestClient

from max_browser_entry import build_runtime_app
from max_browser_native_adapter import BrowserNativeAdapter


class SyntheticNativeAdapter:
    def __init__(self):
        self.preclick_guard = lambda _request: True

    def __call__(self, _request):
        raise AssertionError("the health-only fixture must never invoke MAX transport")


def test_runtime_builds_exact_s23_roles_and_serves_health_without_peer_calls(
    tmp_path, monkeypatch
):
    credentials_file = tmp_path / "ingress.json"
    credentials_file.write_text(
        json.dumps([{
            "token_sha256": hashlib.sha256(b"synthetic-s22-token").hexdigest(),
            "role": "S22",
            "subject": "s22-synthetic",
        }]),
        encoding="utf-8",
    )
    state_token = tmp_path / "state.token"
    state_token.write_text("synthetic-state-token", encoding="utf-8")
    asset_token = tmp_path / "asset.token"
    asset_token.write_text("synthetic-asset-token", encoding="utf-8")
    monkeypatch.setenv("S23_INGRESS_CREDENTIALS_FILE", str(credentials_file))
    monkeypatch.setenv("S23_STATE_TOKEN_FILE", str(state_token))
    monkeypatch.setenv("S23_ASSET_TOKEN_FILE", str(asset_token))
    monkeypatch.setenv("S23_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("S23_EXECUTOR_IDENTITY", "s23-synthetic-instance")
    native = SyntheticNativeAdapter()
    monkeypatch.setattr(
        BrowserNativeAdapter,
        "from_installed_01528",
        classmethod(lambda _cls, **_kwargs: native),
    )

    app = build_runtime_app()
    with TestClient(app) as client:
        response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"state": "live", "role": "S23"}


def test_runtime_refuses_duplicate_secret_json_keys(tmp_path, monkeypatch):
    credentials_file = tmp_path / "ingress.json"
    credentials_file.write_text(
        '[{"token_sha256":"' + "a" * 64 + '","role":"S22","role":"S21","subject":"s22"}]',
        encoding="utf-8",
    )
    monkeypatch.setenv("S23_INGRESS_CREDENTIALS_FILE", str(credentials_file))
    monkeypatch.setenv("S23_STATE_TOKEN_FILE", str(credentials_file))
    monkeypatch.setenv("S23_ASSET_TOKEN_FILE", str(credentials_file))
    monkeypatch.setenv("S23_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("S23_EXECUTOR_IDENTITY", "s23-synthetic-instance")
    try:
        build_runtime_app()
    except RuntimeError as exc:
        assert str(exc) == "S23_CREDENTIALS_INVALID"
    else:
        raise AssertionError("duplicate credential keys must fail closed")


def test_compose_keeps_s23_internal_and_initializes_named_volume_as_nonroot():
    import yaml

    compose = Path(__file__).with_name("compose.max-browser.yaml")
    document = yaml.safe_load(compose.read_text(encoding="utf-8"))
    service = document["services"]["max-browser"]
    initializer = document["services"]["browser-state-init"]
    assert service["image"] == initializer["image"] == "max-postiz-max-browser:0.15.28"
    assert service["user"] == "10001:10001"
    assert "ports" not in service
    assert service["read_only"] is True
    assert service["depends_on"]["browser-state-init"]["condition"] == "service_completed_successfully"
    assert initializer["network_mode"] == "none"
    assert initializer["user"] == "0:0"
    assert initializer["cap_drop"] == ["ALL"]
    assert initializer["cap_add"] == ["CHOWN"]


def test_s23_dockerfile_cannot_fall_back_from_exact_01528_image():
    dockerfile = Path(__file__).with_name("Dockerfile.max-browser").read_text(
        encoding="utf-8"
    )
    assert "ARG EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28" in dockerfile
    assert "assert p.__version__ == '0.15.28'" in dockerfile
    assert "assert m.version('max-postiz-agent') == '0.15.28'" in dockerfile
    assert "USER 10001:10001" in dockerfile
    assert '"-m", "max_browser_entry"' in dockerfile
    assert "0.15.22" not in dockerfile and "0.15.18" not in dockerfile
