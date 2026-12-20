"""Normalize a stored Inbox event for NEWS without advancing its processing flag.

The caller supplies a trusted channel binding, verifies collection rights and
runs the ordinary NEWS gates before committing an observation. Catalog URLs
alone cannot supply a numeric channel binding.
"""

import re

from legacy_collector_adapter import candidate_from_legacy_item
from max_postiz_agent.collectors import messenger_items
from max_postiz_agent.db import Inbox


def inbox_candidate(row: Inbox, source: dict) -> dict:
    platform, payload = row.platform, row.payload
    if platform not in ("telegram", "max") or source.get("kind") != platform:
        raise ValueError("NEWS_INBOX_PLATFORM_MISMATCH")
    channel = source.get("url")
    origin = "https://t.me/" if platform == "telegram" else "https://max.ru/"
    if not isinstance(channel, str) or not re.fullmatch(
        re.escape(origin) + r"[A-Za-z0-9_-]+", channel
    ):
        raise ValueError("NEWS_INBOX_CHANNEL_INVALID")
    if not isinstance(payload, dict) or not row.event_key or row.processed is not False:
        raise ValueError("NEWS_INBOX_EVENT_INVALID")
    if platform == "telegram":
        keys = [k for k in ("channel_post", "edited_channel_post") if k in payload]
        if len(keys) != 1:
            raise ValueError("NEWS_INBOX_EVENT_INVALID")
        msg = payload[keys[0]]
        chat = msg.get("chat") if isinstance(msg, dict) else None
        if not isinstance(chat, dict) or chat.get("type") != "channel":
            raise ValueError("NEWS_INBOX_CHANNEL_INVALID")
        chat_id, mid, stamp = chat.get("id"), msg.get("message_id"), msg.get("date")
        if (
            type(mid) is not int
            or mid <= 0
            or not isinstance(msg.get("text", msg.get("caption")), str)
        ):
            raise ValueError("NEWS_INBOX_MESSAGE_INVALID")
    else:
        msg = payload.get("message")
        if not isinstance(msg, dict) or payload.get("update_type") not in (
            "message_created",
            "message_edited",
        ):
            raise ValueError("NEWS_INBOX_EVENT_INVALID")
        recipient, body = msg.get("recipient"), msg.get("body")
        if not isinstance(recipient, dict) or not isinstance(body, dict):
            raise ValueError("NEWS_INBOX_MESSAGE_INVALID")
        chat_id, stamp = recipient.get("chat_id"), msg.get("timestamp")
        if not isinstance(body.get("mid"), str) or not isinstance(body.get("text"), str):
            raise ValueError("NEWS_INBOX_MESSAGE_INVALID")
    if type(chat_id) is not int or chat_id == 0 or str(chat_id) != source.get("external_chat_id"):
        raise ValueError("NEWS_INBOX_CHANNEL_MISMATCH")
    if type(stamp) is not int or not 0 < stamp <= (
        253402300799 if platform == "telegram" else 253402300799000
    ):
        raise ValueError("NEWS_INBOX_TIMESTAMP_INVALID")
    (item,) = messenger_items(platform, payload, source)
    candidate = candidate_from_legacy_item(source.get("source_id"), item)
    if not re.fullmatch(re.escape(channel) + r"/[A-Za-z0-9_.-]+", candidate["url"]) or (
        candidate["url"].rsplit("/", 1)[1] in (".", "..")
    ):
        raise ValueError("NEWS_INBOX_LINK_MISMATCH")
    if platform == "telegram" and "edit_date" in msg:
        edited = msg["edit_date"]
        if type(edited) is not int or not stamp <= edited <= 253402300799:
            raise ValueError("NEWS_INBOX_TIMESTAMP_INVALID")
        candidate["updated_at"] = edited
    return candidate
