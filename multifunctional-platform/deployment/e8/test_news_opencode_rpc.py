"""Synthetic checks for the NEWS-only OpenCode service-DNS boundary."""

from __future__ import annotations

import io
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

import news_prepare_runner
import serve_news_opencode


@pytest.mark.skipif(os.name != "nt", reason="Windows stat creation-time behavior only")
def test_config_file_identity_uses_file_id_without_windows_ctime():
    first = SimpleNamespace(
        st_dev=11, st_ino=22, st_mode=0o100600, st_uid=1000, st_gid=1000,
        st_size=5, st_mtime_ns=100, st_ctime_ns=200,
    )
    same_file = SimpleNamespace(
        st_dev=11, st_ino=22, st_mode=0o100600, st_uid=1000, st_gid=1000,
        st_size=5, st_mtime_ns=100, st_ctime_ns=201,
    )
    replacement = SimpleNamespace(
        st_dev=11, st_ino=23, st_mode=0o100600, st_uid=1000, st_gid=1000,
        st_size=5, st_mtime_ns=100, st_ctime_ns=200,
    )
    assert serve_news_opencode._file_identity(first) == serve_news_opencode._file_identity(same_file)
    assert serve_news_opencode._file_identity(first) != serve_news_opencode._file_identity(replacement)


def test_rpc_wrapper_binds_only_the_assigned_private_interface(tmp_path, monkeypatch, capsys):
    gateway_token = "synthetic-gateway-token-that-must-not-be-logged"  # noqa: S105 - synthetic fixture
    monkeypatch.setenv("MODEL_GATEWAY_TOKEN", gateway_token)
    monkeypatch.setenv("OPENCODE_CONFIG", "ambient-untrusted-config-path")
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", "ambient-untrusted-config-json")
    monkeypatch.setenv("OPENCODE_CONFIG_DIR", "ambient-untrusted-config-root")
    monkeypatch.setenv("OPENCODE_CONFIG_FUTURE", "ambient-future-config-selector")
    monkeypatch.setenv("oPeNcOdE_cOnFiG_custom", "ambient-mixed-case-selector")
    original_path = os.environ.get("PATH")
    runtime = tmp_path / "runtime"
    (runtime / "data/opencode-runtime").mkdir(parents=True)
    (runtime / "data/opencode-runtime/opencode.json").write_text(
        '{"permissions":[{"action":"*","resource":"*","effect":"deny"}],'
        '"provider":"synthetic-only"}', encoding="utf-8",
    )
    if os.name != "nt":
        runtime.chmod(0o700)
        (runtime / "data").chmod(0o700)
        (runtime / "data/opencode-runtime").chmod(0o700)
        (runtime / "data/opencode-runtime/opencode.json").chmod(0o600)
    access = tmp_path / "access"
    access.mkdir()
    session = tmp_path / "session"
    session.mkdir(mode=0o700)
    monkeypatch.setattr(serve_news_opencode.os, "getuid", lambda: access.stat().st_uid, raising=False)
    calls = []

    class Child:
        stdout = io.StringIO("server password synthetic-rpc-password\nprovider warning hidden\n")

        @staticmethod
        def wait():
            return 0

        @staticmethod
        def terminate():
            pass

    def fake_popen(command, **kwargs):
        calls.append((command, kwargs))
        return Child()

    monkeypatch.setattr(serve_news_opencode.signal, "signal", lambda *_: None)
    assert serve_news_opencode.run(
        runtime, "/usr/local/bin/opencode", "172.31.10.2", "172.31.10.0/28", access,
        session_root=session, popen=fake_popen, test_only_allow_no_nofollow=True,
    ) == 0
    command, kwargs = calls[0]
    assert command == [
        "/usr/local/bin/opencode", "serve", "--hostname", "172.31.10.2", "--port", "4108",
    ]
    assert kwargs["cwd"] == session.resolve()
    assert not any(key.upper().startswith("OPENCODE_CONFIG") for key in kwargs["env"])
    assert kwargs["env"].get("PATH") == original_path
    nested = runtime / "data/opencode-runtime/opencode.json"
    project = session / "opencode.json"
    assert not (runtime / "opencode.json").exists()
    assert project.read_bytes() == nested.read_bytes()
    assert json.loads(project.read_bytes())["permissions"] == [
        {"action": "*", "resource": "*", "effect": "deny"},
    ]
    if os.name != "nt":
        assert project.stat().st_mode & 0o777 == 0o600
    value = json.loads((access / "access.json").read_bytes())
    assert value == {"base_url": "http://news-prepare-opencode:4108",
                     "password": "synthetic-rpc-password"}
    if os.name != "nt":
        assert (access / "access.json").stat().st_mode & 0o777 == 0o600
    output = capsys.readouterr()
    assert "synthetic-rpc-password" not in output.out + output.err
    assert gateway_token not in output.out + output.err
    assert "provider warning hidden" not in output.out + output.err


def test_rpc_wrapper_requires_exact_config_file_before_start(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    if os.name != "nt":
        runtime.chmod(0o700)
    access = tmp_path / "access"
    access.mkdir()
    monkeypatch.setattr(serve_news_opencode.os, "getuid", lambda: runtime.stat().st_uid, raising=False)

    def forbidden_start(*_args, **_kwargs):
        pytest.fail("OpenCode must not start when its pinned config is absent")

    with pytest.raises(ValueError, match="NEWS_OPENCODE_CONFIG_SOURCE_INVALID"):
        serve_news_opencode.run(
            runtime, "/usr/local/bin/opencode", "172.31.10.2", "172.31.10.0/28", access,
            popen=forbidden_start, test_only_allow_no_nofollow=True,
        )


def test_rpc_dockerfile_initializes_runtime_volume_for_nonroot_uid():
    from pathlib import Path

    dockerfile = Path(__file__).with_name("Dockerfile.news-opencode-rpc").read_text(encoding="utf-8")
    init_line = " ".join(dockerfile.splitlines()[
        next(index for index, line in enumerate(dockerfile.splitlines())
             if line.startswith("RUN mkdir -p")):
        next(index for index, line in enumerate(dockerfile.splitlines())
             if line.startswith("ENV PYTHONPATH"))
    ])
    assert "/runtime/data/opencode-runtime" in init_line
    assert "chown -R 10001:10001" in init_line
    assert "/runtime" in init_line
    assert "chmod 0700 /runtime /runtime/data /runtime/data/opencode-runtime" in init_line
    assert dockerfile.index("chown -R 10001:10001") < dockerfile.index("USER 10001:10001")
    assert "chmod 0555 /usr/local/bin/opencode" in init_line
    assert 'mktemp -d /tmp/opencode-version.XXXXXXXX' in dockerfile
    version_check = 'test "$(HOME="$state" /usr/local/bin/opencode --version)" = "opencode v2.0.17"'
    assert dockerfile.index("USER 10001:10001") < dockerfile.index(version_check)


def test_rpc_compose_dockerfile_and_copy_sources_resolve_from_build_context():
    e8_dir = Path(__file__).resolve().parent
    platform_root = e8_dir.parents[1]
    compose = (e8_dir / "compose.news-ru-opencode-rpc.yaml").read_text(encoding="utf-8")
    rpc_service = compose.split("\n  news-prepare-opencode:", 1)[1].split("\nnetworks:", 1)[0]
    assert "      EDITORIAL_OPENCODE_TRANSPORT: service_dns" in rpc_service
    context_match = re.search(r"(?m)^\s+context:\s*(\S+)\s*$", compose)
    dockerfile_match = re.search(r"(?m)^\s+dockerfile:\s*(\S+)\s*$", compose)
    assert context_match and dockerfile_match
    context = (e8_dir / context_match.group(1)).resolve()
    assert context == platform_root.resolve()
    dockerfile_path = context / dockerfile_match.group(1)
    assert dockerfile_path == e8_dir / "Dockerfile.news-opencode-rpc"
    dockerfile = dockerfile_path.read_text(encoding="utf-8")
    copy_sources = []
    for line in dockerfile.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] == "COPY" and not any(
            part.startswith("--from=") for part in parts[1:-1]
        ):
            copy_sources.extend(parts[1:-1])
    assert copy_sources == [
        "deployment/e8/serve_news_opencode.py",
        "profiles/news_opencode_native.py",
        "profiles/news_opencode_native_rpc.py",
    ]
    assert all((context / source).is_file() for source in copy_sources)


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits are not inspectable on Windows")
def test_rpc_wrapper_does_not_replace_untrusted_project_config(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    source_parent = runtime / "data/opencode-runtime"
    source_parent.mkdir(parents=True)
    runtime.chmod(0o700)
    (runtime / "data").chmod(0o700)
    source_parent.chmod(0o700)
    config = source_parent / "opencode.json"
    config.write_text('{"permissions":[{"action":"*","resource":"*","effect":"deny"}]}', encoding="utf-8")
    config.chmod(0o600)
    project = runtime / "opencode.json"
    project.write_text("untrusted", encoding="utf-8")
    project.chmod(0o644)
    monkeypatch.setattr(serve_news_opencode.os, "getuid", lambda: runtime.stat().st_uid, raising=False)
    access = tmp_path / "access"
    access.mkdir()

    with pytest.raises(ValueError, match="NEWS_OPENCODE_PROJECT_CONFIG_UNTRUSTED"):
        serve_news_opencode.run(
            runtime, "/usr/local/bin/opencode", "172.31.10.2", "172.31.10.0/28", access,
            popen=lambda *_args, **_kwargs: pytest.fail("must reject before process start"),
        )
    assert project.read_text(encoding="utf-8") == "untrusted"


@pytest.mark.parametrize("address, subnet", [
    ("0.0.0.0", "172.31.10.0/28"),  # noqa: S104 - explicit rejection fixture
    ("127.0.0.1", "127.0.0.0/8"),
    ("8.8.8.8", "8.8.8.0/24"),
    ("172.31.10.1", "172.31.10.0/28"),  # Docker bridge gateway
    ("172.31.10.2", "172.31.11.0/28"),
    ("2001:db8::2", "2001:db8::/64"),
    ("not-an-ip", "172.31.10.0/28"),
])
def test_rpc_wrapper_rejects_non_interface_or_unpinned_addresses(address, subnet):
    with pytest.raises(ValueError, match="NEWS_OPENCODE_RPC_BIND_INVALID"):
        serve_news_opencode.server_argv("/usr/local/bin/opencode", address, subnet)


def test_rpc_wrapper_requires_owned_directory_and_writes_only_auth_receipt(tmp_path, monkeypatch):
    access = tmp_path / "access"
    access.mkdir()
    monkeypatch.setattr(serve_news_opencode.os, "getuid", lambda: access.stat().st_uid, raising=False)
    serve_news_opencode._write_access(access, "secret-value")
    payload = json.loads((access / "access.json").read_bytes())
    assert set(payload) == {"base_url", "password"}
    assert payload["base_url"] == "http://news-prepare-opencode:4108"
    assert not (access / "opencode.json").exists()
    with pytest.raises(ValueError, match="NEWS_OPENCODE_RPC_CREDENTIAL_INVALID"):
        serve_news_opencode._write_access(access, "bad\ncredential")


def test_news_rpc_readiness_uses_exact_dns_url_and_disables_redirects(tmp_path, monkeypatch):
    import max_postiz_agent.config as agent_config

    root = tmp_path
    access = root / "data/opencode-access/access.json"
    access.parent.mkdir(parents=True)
    access.write_text(json.dumps({
        "base_url": "http://news-prepare-opencode:4108", "password": "synthetic-password",
    }), encoding="utf-8")
    options = {"base_url_env": "OPENCODE_BASE_URL"}
    settings = SimpleNamespace(app={"opencode": options})
    monkeypatch.setenv("EDITORIAL_OPENCODE_TRANSPORT", "service_dns")
    monkeypatch.setenv("OPENCODE_BASE_URL", "http://news-prepare-opencode:4108")
    monkeypatch.setattr(agent_config.Settings, "load", lambda _root: settings)
    observed = {}

    class Client:
        def __init__(self, **kwargs):
            observed.update(kwargs)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def get(self, url, *, auth):
            observed.update({"url": url, "auth": auth})
            request = httpx.Request("GET", url)
            return httpx.Response(200, json={"version": "2.0.17"}, request=request)

    monkeypatch.setattr(httpx, "Client", Client)
    news_prepare_runner._wait_for_opencode(root, 10)
    assert observed["url"] == "http://news-prepare-opencode:4108/api/info"
    assert observed["auth"] == ("opencode", "synthetic-password")
    assert observed["trust_env"] is False
    assert observed["follow_redirects"] is False


def test_news_rpc_readiness_rejects_redirect_and_arbitrary_access_url(tmp_path, monkeypatch):
    import max_postiz_agent.config as agent_config

    root = tmp_path
    access = root / "data/opencode-access/access.json"
    access.parent.mkdir(parents=True)
    access.write_text(json.dumps({"base_url": "http://127.0.0.1:4108", "password": "x"}), encoding="utf-8")
    monkeypatch.setenv("EDITORIAL_OPENCODE_TRANSPORT", "service_dns")
    monkeypatch.setenv("OPENCODE_BASE_URL", "http://news-prepare-opencode:4108")
    monkeypatch.setattr(agent_config.Settings, "load", lambda _root: SimpleNamespace(
        app={"opencode": {"base_url_env": "OPENCODE_BASE_URL"}},
    ))
    with pytest.raises(RuntimeError, match="NEWS_OPENCODE_ENDPOINT_INVALID"):
        news_prepare_runner._wait_for_opencode(root, 10)

    access.write_text(json.dumps({"base_url": "http://news-prepare-opencode:4108", "password": "x"}),
                      encoding="utf-8")

    class RedirectClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        @staticmethod
        def get(url, **_kwargs):
            return httpx.Response(302, headers={"Location": "http://untrusted.invalid/"},
                                  request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "Client", RedirectClient)
    with pytest.raises(RuntimeError, match="NEWS_OPENCODE_REDIRECT_FORBIDDEN"):
        news_prepare_runner._wait_for_opencode(root, 10)
