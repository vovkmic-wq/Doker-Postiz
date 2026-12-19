"""Completion acceptance requires actual decoded tokens for the bound model."""
from copy import deepcopy

import pytest

from check_llama_completion import validate


GOOD = {"model":"hy-mt2-7b-q8", "choices":[{"message":{"content":"Небо голубое."}, "finish_reason":"stop"}],
        "usage":{"prompt_tokens":19, "completion_tokens":6}}


def test_reads_verified_translation():
    assert validate(GOOD, GOOD["model"])["text"] == "Небо голубое."


@pytest.mark.parametrize("bad", ["alias", "empty", "language", "tokens", "boolean", "prompt", "multiple", "failed"])
def test_incomplete_inference_fails(bad):
    data = deepcopy(GOOD)
    if bad == "alias":
        data["model"] = "other"
    elif bad in {"empty", "language"}:
        data["choices"][0]["message"]["content"] = " " if bad == "empty" else "English only"
    elif bad in {"tokens", "boolean"}:
        data["usage"]["completion_tokens"] = 0 if bad == "tokens" else True
    elif bad == "prompt":
        data["usage"]["prompt_tokens"] = 0
    elif bad == "multiple":
        data["choices"].append(data["choices"][0])
    elif bad == "failed":
        data["choices"][0]["finish_reason"] = "error"
    with pytest.raises(ValueError):
        validate(data, GOOD["model"])
