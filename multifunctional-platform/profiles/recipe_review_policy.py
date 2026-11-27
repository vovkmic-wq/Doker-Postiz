"""Versioned text-only C09 rules shared by S10 and its independent verifier."""

from hashlib import sha256
from state_store_service import digest as _sha


def version(label, meaning):
    return {"version": label, "sha256": _sha(meaning)}


PROMPT_SHA256 = "41aa0f269f052e5ef011ee5dc4a56a17354ec01a34183697021b68e9243e95b6"
LEGACY_RUBRIC = version(
    "recipe-original-review-v1",
    {
        "approved": "independent verified and all gates passed",
        "rejected": "explicit independent material finding or failed gate",
        "incomplete": "unverified",
        "source": "full original and normalized recipe",
        "media": "text only",
    },
)
RUBRIC = version("recipe-original-review-v2", {"previous":LEGACY_RUBRIC,"correlation":"sealed operation in prompt"})
GATES = version(
    "recipe-text-gates-v1",
    {
        "gates": [
            "structure",
            "complete",
            "numbers",
            "units",
            "links",
            "russian",
            "rights",
            "media",
            "safety",
        ],
        "numbers": "exact per normalized field including multiplicity",
        "rights": "verified original, terms and C06 grant",
        "media": "text only",
    },
)
FORMAT = version(
    "recipe-review-json-v1", {"verified": "boolean", "issues": "PrepCheckFinding[]", "additional": False}
)


def require_review_policy(payload, expected_format, read, *, historical=False):
    ref = payload["review_prompt"]
    if (
        (payload["rubric"] != RUBRIC and (not historical or payload["rubric"] != LEGACY_RUBRIC))
        or payload["hard_gates_profile"] != GATES
        or expected_format != FORMAT
        or ref["sha256"] != PROMPT_SHA256
        or sha256(read(ref)).hexdigest() != PROMPT_SHA256
    ):
        raise ValueError("RECIPE_REVIEW_POLICY_NOT_PINNED")
