"""Private backup/restore of the four disposable E3 Postiz uploads volumes."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from uuid import uuid4


IMAGE = "max-postiz-profile-api-e3:0.15.28-registry-aed999b7"
IMAGE_ID = "sha256:0cda862f6394659a78564b50cf5688c0e2c6c9bc16bb11ebb434d04797510dd0"
SCRIPT = Path(__file__).resolve().with_name("volume_checkpoint.py")
PROFILES = ("news", "recipes", "finance", "trend-media")


def docker(*args: str, capture: bool = False) -> str:
    result = subprocess.run(["docker", *args], check=True, text=True,
                            stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                            stderr=subprocess.PIPE, timeout=120)
    return result.stdout if capture else ""


def inspect_volume(name: str) -> dict:
    rows = json.loads(docker("volume", "inspect", name, capture=True))
    if len(rows) != 1:
        raise ValueError("E8_VOLUME_INSPECT_INVALID")
    return rows[0]


def inventory(volume: str) -> list[dict]:
    out = docker("run", "--rm", "--network", "none", "--memory=128m", "--cpus=0.25", "--read-only", "--user", "0:0",
                 "--mount", f"type=volume,src={volume},dst=/data,readonly",
                 "--mount", f"type=bind,src={SCRIPT},dst=/tool.py,readonly",
                 "--entrypoint", "/opt/venv/bin/python", IMAGE_ID,
                 "/tool.py", "inventory", "/data", capture=True)
    return json.loads(out)["inventory"]


def archive_volume(volume: str, directory: Path, stem: str) -> dict:
    archive = directory / f"{stem}.tar"
    out = docker("run", "--rm", "--network", "none", "--memory=128m", "--cpus=0.25",
                 "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                 "--user", "0:0", "--mount", f"type=volume,src={volume},dst=/source,readonly",
                 "--mount", f"type=bind,src={directory},dst=/checkpoint",
                 "--mount", f"type=bind,src={SCRIPT},dst=/tool.py,readonly",
                 "--entrypoint", "/opt/venv/bin/python", IMAGE_ID,
                 "/tool.py", "archive", "/source", f"/checkpoint/{archive.name}", capture=True)
    inventory_rows = json.loads(out)["inventory"]
    os.chmod(archive, 0o600)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    return {"archive": archive.name, "sha256": digest, "size_bytes": archive.stat().st_size,
            "inventory": inventory_rows}


def restore_volume(archive: Path, volume: str, directory: Path) -> list[dict]:
    out = docker("run", "--rm", "--network", "none", "--memory=128m", "--cpus=0.25",
                 "--read-only", "--cap-drop", "ALL", "--cap-add", "CHOWN",
                 "--security-opt", "no-new-privileges",
                 "--user", "0:0", "--mount", f"type=bind,src={directory},dst=/checkpoint,readonly",
                 "--mount", f"type=volume,src={volume},dst=/destination",
                 "--mount", f"type=bind,src={SCRIPT},dst=/tool.py,readonly",
                 "--entrypoint", "/opt/venv/bin/python", IMAGE_ID, "/tool.py", "restore",
                 f"/checkpoint/{archive.name}", "/destination", capture=True)
    return json.loads(out)["inventory"]


def run(directory: Path, suffix: str) -> dict:
    if not re.fullmatch(r"[a-z0-9]{8}", suffix) or directory.exists():
        raise ValueError("E8_CHECKPOINT_PATH_OR_SUFFIX_INVALID")
    directory.mkdir(mode=0o700, parents=False)
    os.chmod(directory, 0o700)
    expected_id = docker("image", "inspect", "-f", "{{.Id}}", IMAGE, capture=True).strip()
    if expected_id != IMAGE_ID:
        raise ValueError("E8_CHECKPOINT_RUNTIME_IMAGE_MISMATCH")
    report = {"schema": "e8-e3-upload-volumes-checkpoint/v1", "runtime_image_id": IMAGE_ID,
              "profiles": {}, "cross_scope": "verified_by_exact_inventory"}
    reservation = uuid4().hex
    report["reservation"] = reservation
    for profile in PROFILES:
        source = f"e3ui-{profile}-postiz-uploads"
        source_info = inspect_volume(source)
        if source_info["Labels"].get("org.maxpostiz.e3.instance") != f"e3-{profile}":
            raise ValueError("E8_SOURCE_VOLUME_OWNER_INVALID")
        before = inventory(source)
        checkpoint = archive_volume(source, directory, profile)
        if checkpoint["inventory"] != before or inventory(source) != before:
            raise ValueError("E8_SOURCE_CHANGED_DURING_ARCHIVE")
        restored = f"e8-uploadrestore-{profile}-{suffix}"
        try:
            inspect_volume(restored)
        except subprocess.CalledProcessError:
            pass
        else:
            raise ValueError("E8_RESTORE_VOLUME_ALREADY_EXISTS")
        docker("volume", "create", "--label", f"org.maxpostiz.e3.instance=e3-{profile}",
               "--label", "org.maxpostiz.e8.restore-state=candidate",
               "--label", f"org.maxpostiz.e8.reservation={reservation}",
               "--label", f"org.maxpostiz.e8.source-volume={source}", restored, capture=True)
        if inspect_volume(restored)["Labels"].get("org.maxpostiz.e8.reservation") != reservation:
            raise ValueError("E8_RESTORE_VOLUME_ALREADY_EXISTS")
        restore_rows = restore_volume(directory / checkpoint["archive"], restored, directory)
        if restore_rows != before or inventory(restored) != before:
            raise ValueError("E8_RESTORED_VOLUME_MISMATCH")
        target_info = inspect_volume(restored)
        labels = target_info["Labels"]
        if (labels.get("org.maxpostiz.e3.instance") != f"e3-{profile}"
                or labels.get("org.maxpostiz.e8.restore-state") != "candidate"
                or labels.get("org.maxpostiz.e8.source-volume") != source):
            raise ValueError("E8_RESTORED_VOLUME_LABEL_INVALID")
        report["profiles"][profile] = {"source_volume": source, "restore_volume": restored,
                                      "archive": checkpoint["archive"],
                                      "archive_sha256": checkpoint["sha256"],
                                      "archive_size_bytes": checkpoint["size_bytes"],
                                      "inventory": before, "mode_size_hash_and_scope_match": True}
    uploaded_path = "2026/11/27/f4a8e95d80e7fa59df654b69137e422c.png"
    if not any(row["path"] == uploaded_path for row in report["profiles"]["news"]["inventory"]):
        raise ValueError("E8_POSTIZ_ASSET_MISSING_FROM_NEWS_VOLUME")
    if any(any(row["path"] == uploaded_path for row in report["profiles"][profile]["inventory"])
           for profile in PROFILES if profile != "news"):
        raise ValueError("E8_POSTIZ_ASSET_CROSSED_PROFILE_SCOPE")
    restored_names = {data["restore_volume"] for data in report["profiles"].values()}
    for profile in PROFILES:
        mounts = json.loads(docker("inspect", "-f", "{{json .Mounts}}",
                                   f"e3ui-{profile}-postiz-1", capture=True))
        mounted = {row.get("Name") for row in mounts if row.get("Type") == "volume"}
        if restored_names & mounted:
            raise ValueError("E8_RESTORE_VOLUME_ATTACHED_TO_RUNNING_PROFILE")
    report["synthetic_postiz_upload_scope"] = "news_only"
    report["restore_volumes_attached_to_running_profiles"] = False
    (directory / "receipt.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    os.chmod(directory / "receipt.json", 0o600)
    return report


def verified_volume(directory: Path, profile: str, expected_sha256: str) -> str:
    """Select a recovered volume by independently retained receipt and current contents."""
    if profile not in PROFILES or not re.fullmatch(r"[a-f0-9]{64}", expected_sha256):
        raise ValueError("E8_CHECKPOINT_SELECTOR_INVALID")
    raw = (directory / "receipt.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("E8_CHECKPOINT_RECEIPT_CHANGED")
    report = json.loads(raw)
    if (report["schema"] != "e8-e3-upload-volumes-checkpoint/v1" or report["runtime_image_id"] != IMAGE_ID
            or set(report["profiles"]) != set(PROFILES) or report["restore_volumes_attached_to_running_profiles"] is not False):
        raise ValueError("E8_CHECKPOINT_RECEIPT_INVALID")
    row = report["profiles"][profile]
    source = f"e3ui-{profile}-postiz-uploads"
    name = row["restore_volume"]
    if (not re.fullmatch(rf"e8-uploadrestore-{profile}-[a-z0-9]{{8}}", name)
            or row["source_volume"] != source or row["mode_size_hash_and_scope_match"] is not True):
        raise ValueError("E8_CHECKPOINT_SCOPE_MISMATCH")
    info = inspect_volume(name)
    if (info["Name"] != name or info["Labels"].get("org.maxpostiz.e3.instance") != f"e3-{profile}"
            or info["Labels"].get("org.maxpostiz.e8.source-volume") != source):
        raise ValueError("E8_RESTORED_VOLUME_LABEL_INVALID")
    labels = info["Labels"]
    reservation = report.get("reservation")
    if reservation is None:
        if labels.get("org.maxpostiz.e8.restore-state") != "verified":
            raise ValueError("E8_RESTORE_RESERVATION_MISMATCH")
    elif (not re.fullmatch(r"[a-f0-9]{32}", reservation)
          or labels.get("org.maxpostiz.e8.reservation") != reservation
          or labels.get("org.maxpostiz.e8.restore-state") != "candidate"):
        raise ValueError("E8_RESTORE_RESERVATION_MISMATCH")
    if inventory(name) != row["inventory"]:
        raise ValueError("E8_RESTORED_VOLUME_MISMATCH")
    return name


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("suffix", nargs="?")
    parser.add_argument("--verify-for", choices=PROFILES)
    parser.add_argument("--receipt-sha256")
    args = parser.parse_args()
    if args.verify_for and args.receipt_sha256 and not args.suffix:
        print(verified_volume(args.directory, args.verify_for, args.receipt_sha256))
        return
    if not args.suffix or args.verify_for or args.receipt_sha256:
        parser.error("provide a new suffix or both --verify-for and --receipt-sha256")
    print(json.dumps(run(args.directory, args.suffix), sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
