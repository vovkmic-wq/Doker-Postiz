"""pytest adapter for the shared E7 trend-selection integration assertions."""

import pytest

from trend_score_integration import AcceptanceSkip, run_registered_score_command_and_replay


def test_registered_score_command_and_replay(tmp_path):
    try:
        run_registered_score_command_and_replay(tmp_path)
    except AcceptanceSkip as error:
        pytest.skip(str(error))
