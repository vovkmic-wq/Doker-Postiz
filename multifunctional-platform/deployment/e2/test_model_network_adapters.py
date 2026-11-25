"""Contracts for model service discovery inside the isolated AI network."""

import pytest

import madlad_container_entry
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
    server = service.ThreadingHTTPServer(("127.0.0.1", 18099), object)
    assert calls == [(madlad_container_entry.LISTEN_ADDRESS, object, (), {})]


def test_llama_server_binds_container_interface_for_private_network():
    argv = server_argv("/runtime/llama-server", "/artifacts/model.gguf", "qwen35-9b", 8083)

    assert argv == ["/runtime/llama-server", "--model", "/artifacts/model.gguf",
                    "--alias", "qwen35-9b", "--host", "0.0.0.0", "--port", "8083",
                    "--threads", "2", "--ctx-size", "512", "--batch-size", "128",
                    "--ubatch-size", "32", "--n-gpu-layers", "0", "--parallel", "1"]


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
