import httpx
import pytest

import storage_application_evidence as metrics


@pytest.mark.parametrize("status,body,ready", [
    (200, b'{"state":"ready"}', True),
    (200, b'{"state":"ready","state":"not_ready"}', False),
    (200, b'{"state":"live"}', False),
    (200, b"x" * 4097, False),
    (307, b'{"state":"ready"}', False),
    (503, b'{"state":"ready"}', False),
])
def test_readiness_uses_bounded_read_only_http_and_refuses_redirects(status, body, ready):
    requests = []

    def endpoint(request):
        requests.append(request)
        return httpx.Response(status, headers={"Location": "http://other:4007/health/ready"},
                              stream=httpx.ByteStream(body))

    with httpx.Client(transport=httpx.MockTransport(endpoint), trust_env=False, follow_redirects=False) as client:
        assert metrics._http_ready(client, "http://c05:4007/health/ready", {"state": "ready"}) is ready
    assert len(requests) == 1 and requests[0].method == "GET"


@pytest.mark.parametrize("url", [
    "http://c05/health/ready", "http://user@c05:4007/health/ready", "http://c05:4007/v1/publish",
    "http://c05:4007/health/ready?token=unexpected",
])
def test_readiness_url_must_target_declared_health_contract(url):
    with pytest.raises(ValueError, match="STORAGE_APPLICATION_URL_INVALID"):
        metrics._health_url(url, "/health/ready")
