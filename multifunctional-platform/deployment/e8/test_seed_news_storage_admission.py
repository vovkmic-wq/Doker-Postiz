"""Synthetic admission input contract for the real NEWS Compose worker."""

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "profiles"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from seed_news_storage_admission import seed
from storage_admission import check_storage_admission, valid_durable_admission_receipt


@pytest.mark.parametrize("profile", ["news", "finance", "recipes"])
def test_seeded_inputs_admit_only_the_named_fixture(tmp_path: Path, profile: str):
    directory = tmp_path / "admission"
    directory.mkdir()
    instance = f"e8-{profile}-fixture"
    seed(directory, instance, profile=profile)
    env = {"EDITORIAL_STORAGE_ADMISSION_MODE": "synthetic_test",
           "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(directory), "E8_SYNTHETIC_TRANSPORT": "1"}

    allowed = check_storage_admission("new_preparation", instance_id=instance,
                                      profile=profile, env=env)
    wrong_instance = check_storage_admission("new_preparation", instance_id=f"e8-{profile}-other",
                                             profile=profile, env=env)

    assert allowed["allowed"] is True and allowed["reason_code"] == "STORAGE_ADMISSION_ALLOWED"
    assert valid_durable_admission_receipt(allowed, operation="new_preparation",
                                           instance_id=instance, profile=profile)
    assert wrong_instance["allowed"] is False
    assert wrong_instance["reason_code"] == "STORAGE_ADMISSION_SNAPSHOT_SCOPE_MISMATCH"
    policy = json.loads((directory / "policy.json").read_text(encoding="utf-8"))
    snapshot = json.loads((directory / "snapshot.json").read_text(encoding="utf-8"))
    assert policy["synthetic_only"] is True and policy["mode"] == "dry_run"
    assert snapshot["instance_id"] == instance
    with pytest.raises(FileExistsError):
        seed(directory, instance, profile=profile)
