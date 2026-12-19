"""A short native slot must reject a full review before the generation effect starts."""

import json
from unittest.mock import Mock, patch

import httpx
import pytest

from recipe_native_review import capture_step, check_review_context


@pytest.mark.parametrize(("capacity", "fits"), [(4096, False), (4684, False), (4685, True), (8192, True)])
def test_review_requires_space_for_every_output_token(capacity, fits):
    request = {
        "messages": [{"role": "user", "content": "sample"}],
        "model": "qwen25-coder-7b",
        "max_tokens": 1024,
    }
    paths = []

    def reply(call):
        paths.append(call.url.path)
        if call.url.path == "/props":
            result = {
                "model_alias": request["model"],
                "total_slots": 1,
                "default_generation_settings": {"n_ctx": capacity},
            }
        elif call.url.path == "/apply-template":
            assert json.loads(call.content) == request
            result = {"prompt": "rendered"}
        else:
            assert json.loads(call.content) == {
                "content": "rendered",
                "add_special": True,
                "parse_special": True,
            }
            result = {"tokens": [2] * 3661}
        return httpx.Response(200, json=result)

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        if fits:
            check_review_context(client, request)
        else:
            executor = Mock()
            with (
                patch("recipe_native_review.checked_effect"),
                pytest.raises(ValueError, match="CONTEXT_INSUFFICIENT"),
            ):
                capture_step(
                    {},
                    {},
                    executor,
                    None,
                    "review_generate",
                    None,
                    preflight=lambda: check_review_context(client, request),
                )
            executor.run_once.assert_not_called()
    assert paths == ["/props", "/apply-template", "/tokenize"]
