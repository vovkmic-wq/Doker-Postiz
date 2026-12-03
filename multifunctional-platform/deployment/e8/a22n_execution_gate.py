"""Shared fail-closed gate for the still-unaccepted NEWS RU A22-N flow."""

from __future__ import annotations

import argparse
import sys


# No status is executable until the full-stack lock and runtime evidence are reviewed.
NEWS_RU_EXECUTABLE_PLAN_STATUSES = frozenset()


class ExecutionGateError(RuntimeError):
    """Stable refusal for a NEWS RU candidate without executable authorization."""


def require_news_russian_executable_plan(plan: dict) -> None:
    """Reject every current NEWS RU plan before controller or runner side effects."""
    if (
        not isinstance(plan, dict)
        or plan.get("plan_status") not in NEWS_RU_EXECUTABLE_PLAN_STATUSES
    ):
        raise ExecutionGateError("A22N_CANDIDATE_PLAN_NOT_EXECUTABLE")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--news-russian", action="store_true", required=True)
    parser.add_argument("--plan-status")
    args = parser.parse_args(argv)
    try:
        require_news_russian_executable_plan({"plan_status": args.plan_status})
    except ExecutionGateError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
