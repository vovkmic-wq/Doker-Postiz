"""Build an offline, test-only Postiz process-layout candidate from pinned E3."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess


HERE = Path(__file__).resolve().parent
BASE_TAG = "max-postiz-linux:0.15.28-e3-28f80a792983"
BASE_IMAGE_ID = "sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9"
CANDIDATE_TAG = "max-postiz-linux:0.15.28-e3-idle-candidate"


def run(args: list[str]) -> str:
    result = subprocess.run(args, check=True, capture_output=True, text=True, timeout=180)
    return result.stdout.strip()


def build() -> dict[str, str]:
    image = run(["docker", "image", "inspect", "--format", "{{.Id}}", BASE_TAG])
    if image != BASE_IMAGE_ID:
        raise RuntimeError("E3_BASE_IMAGE_ID_MISMATCH")
    run([
        "docker", "build", "--pull=false", "--network=none", "--file", str(HERE / "Dockerfile"),
        "--tag", CANDIDATE_TAG, str(HERE),
    ])
    candidate_id = run(["docker", "image", "inspect", "--format", "{{.Id}}", CANDIDATE_TAG])
    if not candidate_id.startswith("sha256:") or len(candidate_id) != len("sha256:") + 64:
        raise RuntimeError("E3_CANDIDATE_IMAGE_ID_INVALID")
    config = json.loads(run([
        "docker", "image", "inspect", "--format", "{{json .Config}}", CANDIDATE_TAG,
    ]))
    if config.get("Cmd") != ["/bin/sh", "/adapter/idle-candidate/start-production.sh"]:
        raise RuntimeError("E3_CANDIDATE_COMMAND_MISMATCH")
    if config.get("Entrypoint") not in (None, []):
        raise RuntimeError("E3_CANDIDATE_ENTRYPOINT_MISMATCH")
    return {"base_image_id": image, "candidate_tag": CANDIDATE_TAG, "candidate_image_id": candidate_id}


if __name__ == "__main__":
    print(json.dumps(build(), sort_keys=True, separators=(",", ":")))
