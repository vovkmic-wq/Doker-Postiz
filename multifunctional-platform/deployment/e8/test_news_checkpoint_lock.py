"""Exercise the fragment inserted before run_due, without a live checkpoint."""

import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest


def acquire(lock, flock):
    api = SimpleNamespace(LOCK_EX=2, LOCK_NB=4, flock=flock)
    fragment = Path(__file__).with_name("news_checkpoint_lock.py.inc").read_text("utf8")
    exec(fragment, {"os": os, "lock": lock, "fcntl": api})


def test_busy_then_ready(tmp_path):
    flock = Mock(side_effect=[BlockingIOError(), BlockingIOError(), None])
    with (tmp_path / "lock").open("xb") as lock, patch("time.sleep") as sleep:
        acquire(lock, flock)
        assert flock.call_count == 3 and sleep.call_count == 2
        flock.assert_called_with(lock, 6)
        sleep.assert_called_with(0.25)


@pytest.mark.parametrize("error, attempts", [(BlockingIOError, 5), (PermissionError, 1)])
def test_fail_closed(tmp_path, error, attempts):
    flock = Mock(side_effect=error)
    with (tmp_path / "lock").open("xb") as lock, patch("time.sleep") as sleep:
        with pytest.raises(error):
            acquire(lock, flock)
        assert flock.call_count == attempts and sleep.call_count == attempts - 1


def test_replaced_path(tmp_path):
    with (tmp_path / "lock").open("xb") as lock, patch("os.path.samestat", return_value=False):
        with pytest.raises(RuntimeError, match="CHECKPOINT_LOCK_CHANGED"):
            acquire(lock, Mock())
