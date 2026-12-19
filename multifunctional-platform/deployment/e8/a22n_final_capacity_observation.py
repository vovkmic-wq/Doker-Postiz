"""Collect two sequential, nonce-bound capacity receipts without authorizing effects.

This coordinator is an adapter seam only: callers must provide the observer
transport and durable receipt consumer. It performs one challenge/exchange/consume
per observation and never retries an unknown or failed step. It does not create
Docker resources or prove that a supplied transport is a genuine live observer.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import re
from typing import Any, Callable, Mapping

from a22n_capacity_challenge import create_capacity_challenge
from a22n_create_authorization import canonical_bytes, parse_authorization_json


VERIFIED_STATUS = "nonce_bound_capacity_receipt_v3_verified_not_authorized"
HASH_RE = re.compile(r"^[a-f0-9]{64}$")


class FinalCapacityObservationError(ValueError):
    """Stable fail-closed error for the two-observation coordinator."""


def _fail(code: str) -> None:
    raise FinalCapacityObservationError(code)


def _utc(value: Any) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        _fail("A22N_FINAL_OBSERVATION_RESULT_INVALID")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise FinalCapacityObservationError("A22N_FINAL_OBSERVATION_RESULT_INVALID") from exc
    if parsed.tzinfo != timezone.utc:
        _fail("A22N_FINAL_OBSERVATION_RESULT_INVALID")
    return parsed


def _challenge_fields(raw: bytes) -> tuple[str, str]:
    try:
        challenge = parse_authorization_json(raw, max_bytes=16 * 1024)
    except ValueError as exc:
        raise FinalCapacityObservationError("A22N_FINAL_OBSERVATION_CHALLENGE_INVALID") from exc
    if (
        not isinstance(challenge, dict)
        or challenge.get("schema") != "a22n-capacity-challenge-v1"
        or not isinstance(challenge.get("request_id"), str)
        or not isinstance(challenge.get("nonce"), str)
    ):
        _fail("A22N_FINAL_OBSERVATION_CHALLENGE_INVALID")
    if raw != canonical_bytes(challenge):
        _fail("A22N_FINAL_OBSERVATION_CHALLENGE_INVALID")
    return challenge["request_id"], hashlib.sha256(challenge["nonce"].encode("ascii")).hexdigest()


def _verified_result(value: Any, *, request_id: str, nonce_sha256: str) -> dict[str, Any]:
    if (
        type(value) is not dict
        or value.get("status") != VERIFIED_STATUS
        or value.get("request_id") != request_id
        or value.get("nonce_sha256") != nonce_sha256
        or type(value.get("sequence")) is not int
        or value["sequence"] < 1
        or not isinstance(value.get("receipt_sha256"), str)
        or not HASH_RE.fullmatch(value["receipt_sha256"])
    ):
        _fail("A22N_FINAL_OBSERVATION_NOT_DURABLY_VERIFIED")
    _utc(value.get("observed_at"))
    return value


def collect_two_final_capacity_observations(
    *,
    policy_sha256: str,
    plan_sha256: str,
    runtime_binding_sha256: str,
    observer_exchange: Callable[[bytes], bytes],
    consume_verified_receipt: Callable[[bytes, bytes, datetime], Mapping[str, Any]],
    clock: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """Perform two ordered challenge/receipt/consume rounds, once each.

    The second round starts only after the first receipt has been durably
    consumed. The consumer must cryptographically verify the owner-pinned v3
    receipt and commit replay state before returning. ``clock`` is an explicit
    seam for deterministic tests; production callers must use a trusted UTC
    clock. Success is still evidence-only and never authorizes Docker create.
    """
    now_fn = clock or (lambda: datetime.now(timezone.utc))
    accepted: list[dict[str, Any]] = []
    challenges: set[str] = set()

    for _index in range(2):
        created_at = now_fn()
        if not isinstance(created_at, datetime) or created_at.tzinfo != timezone.utc:
            _fail("A22N_FINAL_OBSERVATION_CLOCK_INVALID")
        challenge = create_capacity_challenge(
            policy_sha256=policy_sha256,
            plan_sha256=plan_sha256,
            runtime_binding_sha256=runtime_binding_sha256,
            now=created_at,
        )
        challenge_digest = hashlib.sha256(challenge).hexdigest()
        if challenge_digest in challenges:
            _fail("A22N_FINAL_OBSERVATION_CHALLENGE_REPLAY")
        challenges.add(challenge_digest)
        request_id, nonce_sha256 = _challenge_fields(challenge)

        # Exactly one exchange. A timeout/lost response propagates; no retry.
        receipt = observer_exchange(challenge)
        if not isinstance(receipt, bytes):
            _fail("A22N_FINAL_OBSERVATION_RECEIPT_INVALID")
        # Exactly one durable consume. Unknown commit outcomes must raise; no retry.
        checked = consume_verified_receipt(challenge, receipt, now_fn())
        result = _verified_result(checked, request_id=request_id, nonce_sha256=nonce_sha256)
        observed_at = _utc(result["observed_at"])

        if accepted:
            previous = accepted[-1]
            if result["sequence"] <= previous["sequence"]:
                _fail("A22N_FINAL_OBSERVATION_SEQUENCE_NOT_INCREASING")
            if observed_at <= _utc(previous["observed_at"]):
                _fail("A22N_FINAL_OBSERVATION_TIME_NOT_INCREASING")
        accepted.append(
            {
                "request_id": request_id,
                "sequence": result["sequence"],
                "observed_at": result["observed_at"],
                "receipt_sha256": result["receipt_sha256"],
                "challenge_sha256": challenge_digest,
            }
        )

    return {
        "status": "two_sequential_capacity_observations_verified_not_authorized",
        "observations": accepted,
        "executable": False,
    }
