"""Unit tests for the redacted E8 model-gateway authorization probe."""

import verify_news_gateway_fixture as probe


class _Response:
    def __init__(self, status_code, data=None):
        self.status_code = status_code
        self._data = data or {}

    def json(self):
        return self._data


class _Client:
    def __init__(self, *args, **kwargs):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def get(self, path, *, headers):
        self.calls.append(("get", path, headers))
        if headers["Authorization"].endswith("0" * 64):
            return _Response(401)
        return _Response(200, {"data": [{"id": "qwen35-9b"}, {"id": "qwen25-coder-7b"}]})

    def post(self, path, *, headers, json):
        self.calls.append(("post", path, headers, json))
        return _Response(422)


def test_probe_checks_owner_neighbor_and_unknown_alias_without_inference(tmp_path, monkeypatch):
    token_file = tmp_path / "token"
    token_file.write_text("a" * 64, encoding="utf-8")
    clients = []

    def fake_client(*args, **kwargs):
        client = _Client(*args, **kwargs)
        clients.append(client)
        return client

    monkeypatch.setattr(probe.httpx, "Client", fake_client)
    result = probe.check_gateway(token_file)
    assert result == {"state": "verified", "own_token_models": 200, "neighbor_token": 401,
                      "unknown_alias": 422, "model_calls": 0}
    assert [call[0] for call in clients[0].calls] == ["get", "get", "post"]
    assert clients[0].calls[-1][3]["model"] == "madlad400-3b-q4k-causal-v2"
