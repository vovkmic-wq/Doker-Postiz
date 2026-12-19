from hashlib import sha256
import json

import pytest
from recipe_openai_wire import response_message


def frame(payload):
    return b"data: " + json.dumps(payload).encode() + b"\n\n"


def chunk(role=None, text=None, finish=None):
    delta = {}
    if role:
        delta["role"] = role
    if text:
        delta["content"] = text
    return frame(
        {
            "id": "chat-1",
            "model": "mini",
            "object": "chat.completion.chunk",
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }
    )


def test_sse_finished_message_reproduced_from_original_bytes():
    opening = chunk(role="assistant")
    content = chunk(text="один") + chunk(text=" два")
    end = chunk(finish="stop")
    done = b"data: [DONE]\n\n"
    raw = opening + content + end + done
    assert response_message(raw, streaming=True)["choices"][0]["message"]["content"] == "один два"
    assert sha256(raw).digest() != sha256(opening + end + done).digest()
    for tampered in (
        opening + content + done,
        raw + done,
        opening + content + end,
        raw.replace(b'"index": 0', b'"index": 1', 1),
        opening + content + chunk(finish="length") + done,
        opening + content + end + content + done,
    ):
        with pytest.raises(ValueError):
            response_message(tampered, streaming=True)
