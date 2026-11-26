"""Contracts for model service discovery inside the isolated AI network."""

import pytest
import httpx

import madlad_container_entry
import model_network_probe
from llama_entry import server_argv


def test_madlad_peers_use_fixed_compose_dns_and_internal_listener():
    calls = []

    class Server:
        def __init__(self, address, handler, *args, **kwargs):
            calls.append((address, handler, args, kwargs))

    service = type("Service", (), {"PEER_PROPS": (), "ThreadingHTTPServer": Server})
    madlad_container_entry.configure(service)

    assert service.PEER_PROPS == (
        "http://qwen:8083/props",
        "http://ministral:8083/props",
    )
    service.ThreadingHTTPServer(("127.0.0.1", 18099), object)
    assert calls == [(madlad_container_entry.LISTEN_ADDRESS, object, (), {})]


def test_llama_server_binds_container_interface_for_private_network():
    argv = server_argv("/runtime/llama-server", "/artifacts/model.gguf", "qwen35-9b", 8083)

    assert argv == ["/runtime/llama-server", "--model", "/artifacts/model.gguf",
                    "--alias", "qwen35-9b", "--host", "0.0.0.0", "--port", "8083",  # noqa: S104 - internal Docker bind assertion
                    "--threads", "2", "--ctx-size", "512", "--batch-size", "128",
                    "--ubatch-size", "32", "--n-gpu-layers", "0", "--parallel", "1"]


def test_model_probe_urls_are_bound_to_internal_compose_peers():
    assert model_network_probe._peer_url("http://qwen:8083", "/v1/models") == (
        "http://qwen:8083/v1/models")
    assert model_network_probe._peer_url("http://ministral:8083", "/props") == (
        "http://ministral:8083/props")


@pytest.mark.parametrize("base,path", [
    ("https://qwen:8083", "/props"),
    ("http://127.0.0.1:8083", "/props"),
    ("http://attacker.example:8083", "/props"),
    ("http://user@qwen:8083", "/props"),
    ("http://qwen:8084", "/props"),
    ("http://qwen:8083/path", "/props"),
    ("http://qwen:8083?redirect=1", "/props"),
    ("http://qwen:not-a-port", "/props"),
    ("http://qwen:8083", "//attacker.example/props"),
])
def test_model_probe_rejects_unpinned_urls(base, path):
    with pytest.raises(RuntimeError, match="MODEL_PEER_URL_INVALID"):
        model_network_probe._peer_url(base, path)


def test_model_probe_uses_bounded_non_redirecting_contract_client():
    calls = []

    def respond(request):
        calls.append(request)
        if request.url.path == "/props":
            return httpx.Response(200, json={"is_sleeping": True}, request=request)
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen35-9b"}]}, request=request)
        return httpx.Response(200, json={
            "model": "qwen35-9b", "choices": [{"finish_reason": "stop"}],
        }, request=request)

    with httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=False) as client:
        model_network_probe._check_peer(client, "http://qwen:8083", "qwen35-9b")
    assert [request.url.path for request in calls] == [
        "/props", "/v1/models", "/v1/chat/completions",
    ]
    assert all(request.url.host == "qwen" for request in calls)


def test_model_probe_stops_at_redirect_without_following_it():
    calls = []

    def redirect(request):
        calls.append(request)
        return httpx.Response(302, headers={"Location": "https://attacker.example/"}, request=request)

    with httpx.Client(transport=httpx.MockTransport(redirect), follow_redirects=False) as client:
        with pytest.raises(RuntimeError, match="MODEL_PEER_RESPONSE_INVALID"):
            model_network_probe._check_peer(client, "http://qwen:8083", "qwen35-9b")
    assert len(calls) == 1


def test_model_probe_rejects_oversized_response():
    def oversized(request):
        return httpx.Response(200, content=b"x" * 65537, request=request)

    with httpx.Client(transport=httpx.MockTransport(oversized), follow_redirects=False) as client:
        with pytest.raises(RuntimeError, match="MODEL_PEER_RESPONSE_INVALID"):
            model_network_probe._check_peer(client, "http://qwen:8083", "qwen35-9b")


@pytest.mark.parametrize("alias,port", [("bad alias", 8086), ("qwen35-9b", 80),
                                         ("qwen35-9b", "8086;id")])
def test_llama_listener_rejects_unvalidated_values(alias, port):
    with pytest.raises(ValueError):
        server_argv("/artifacts/llama-server", "/artifacts/model.gguf", alias, port)


@pytest.mark.parametrize("kwargs", [
    {"threads": 0}, {"context": 127}, {"batch": 0}, {"batch": 2, "ubatch": 3},
    {"threads": "1;id"}, {"context": True},
])
def test_llama_listener_rejects_unbounded_resource_values(kwargs):
    with pytest.raises(ValueError):
        server_argv("/runtime/llama-server", "/artifacts/model.gguf", "qwen35-9b", 8083, **kwargs)
