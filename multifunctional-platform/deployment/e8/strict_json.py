"""Strict JSON parsing helpers for evidence artifacts."""

import json


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON_DUPLICATE_KEY")
        result[key] = value
    return result


def loads(raw):
    """Parse JSON and reject duplicate keys at every object nesting level."""
    return json.loads(raw, object_pairs_hook=_unique_object)
