"""Synthetic admission input contract for the real NEWS Compose worker."""

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "profiles"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from seed_news_storage_admission import seed
from storage_admission import check_storage_admission


def test_seeded_inputs_admit_only_the_named_news_fixture(tmp_path: Path):
    directory = tmp_path / "admission"
    directory.mkdir()
    seed(directory, "e8-news-a1b2c3d4")
    env = {"EDITORIAL_STORAGE_ADMISSION_MODE": "synthetic_test",
           "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(directory), "E8_SYNTHETIC_TRANSPORT": "1"}

    allowed = check_storage_admission("new_preparation", instance_id="e8-news-a1b2c3d4",
                                      profile="news", env=env)
    wrong_instance = check_storage_admission("new_preparation", instance_id="e8-news-other",
                                             profile="news", env=env)

    assert allowed["allowed"] is True and allowed["reason_code"] == "STORAGE_ADMISSION_ALLOWED"
    assert wrong_instance["allowed"] is False
    assert wrong_instance["reason_code"] == "STORAGE_ADMISSION_SNAPSHOT_SCOPE_MISMATCH"
    policy = json.loads((directory / "policy.json").read_text(encoding="utf-8"))
    snapshot = json.loads((directory / "snapshot.json").read_text(encoding="utf-8"))
    assert policy["synthetic_only"] is True and policy["mode"] == "dry_run"
    assert snapshot["instance_id"] == "e8-news-a1b2c3d4"
    with pytest.raises(FileExistsError):
        seed(directory, "e8-news-a1b2c3d4")
