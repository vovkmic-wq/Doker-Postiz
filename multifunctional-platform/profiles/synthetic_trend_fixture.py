"""Build hash-bound, synthetic-only inputs for offline trend tests.

This fixture is not evidence of real popularity or permission for external use.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from typing import Any

from trend_score_fixtures import policy


FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "deployment/e7/trend-synthetic-fixture"
ORIGINAL = FIXTURE_ROOT / "original.md"
TERMS = FIXTURE_ROOT / "terms.md"
PUBLISHERS = FIXTURE_ROOT / "publishers.json"
GLASS_GARDENS_FIXTURE = "glass-gardens-v1"
G2_FIXTURE = "paper-moon-lanterns-v2"
G2_FIXTURE_ROOT = FIXTURE_ROOT.with_name("trend-wan-candidate-fixture")
PUBLISHER_FILES = ("publisher-us-a.json", "publisher-gb-b.json", "publisher-jp-c.json")
G2_PINS = {
    "original.md": "28e4abe5aa301a561d35b2d2ec16ef0d2fbc593d4421a5bb61d3fc0fba4c189c",
    "terms.md": "2c12118b1a60dea109444040d1044cefb99ad851c7b2818c89ee56b5af31745a",
    "publishers.json": "4b5c2a414571dfe39864ddceb23febe790c36d649d331cc8a360e2e15f08583f",
    "publisher-us-a.json": "33c4330910fbb749336ffbaa0001a2f176a758ec63228170e691a8c26f3f8b39",
    "publisher-gb-b.json": "4883d947ef3b3be58fcabee467aef57a723bb9d31eee9ba0b3e8f72040c47988",
    "publisher-jp-c.json": "9d0f714a629e2f2f3da153b857f7480ab20ef25f9d8a57268df6f0ac0236a2b9",
}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("SYNTHETIC_FIXTURE_FILE_INVALID")
    return path.read_bytes()


def _read_fixture(fixture: str) -> dict[str, bytes]:
    if fixture == GLASS_GARDENS_FIXTURE:
        paths = [ORIGINAL, TERMS, PUBLISHERS, *(FIXTURE_ROOT / name for name in PUBLISHER_FILES)]
        return {path.name: _read(path) for path in paths}
    if fixture != G2_FIXTURE:
        raise ValueError("SYNTHETIC_FIXTURE_ID_INVALID")
    if G2_FIXTURE_ROOT.is_symlink():
        raise ValueError("SYNTHETIC_FIXTURE_FILE_INVALID")
    files = {name: _read(G2_FIXTURE_ROOT / name) for name in G2_PINS}
    if any(_sha(files[name]) != expected for name, expected in G2_PINS.items()):
        raise ValueError("SYNTHETIC_FIXTURE_HASH_MISMATCH")
    return files


def build_observations(*, window_start: str, window_end: str, observed_at: str,
                       fixture: str = GLASS_GARDENS_FIXTURE) -> list[dict[str, Any]]:
    """Return exact deterministic observations bound to checked fixture bytes."""
    files = _read_fixture(fixture)
    original = files["original.md"]
    terms = files["terms.md"]
    manifest = json.loads(files["publishers.json"])
    if manifest.get("schema") != "synthetic-trend-publishers/v1" or manifest.get("fixture_only") is not True:
        raise ValueError("SYNTHETIC_FIXTURE_MANIFEST_INVALID")
    if manifest.get("claims_real_popularity") is not False:
        raise ValueError("SYNTHETIC_FIXTURE_REAL_TREND_CLAIM_FORBIDDEN")
    original_hash, terms_hash = _sha(original), _sha(terms)
    if b"fictional" not in original.lower() or b"not be posted" not in terms.lower():
        raise ValueError("SYNTHETIC_FIXTURE_SCOPE_MISSING")

    topic_id = manifest["topic_id"]
    topic_label = manifest["topic_label"]
    rows = []
    seen_groups: set[str] = set()
    seen_regions: set[str] = set()
    for item in manifest["publisher_records"]:
        evidence_bytes = files[item["record_file"]]
        evidence = json.loads(evidence_bytes)
        if (evidence.get("fixture_only") is not True
                or evidence.get("publisher_group") != item["publisher_group"]
                or evidence.get("region") != item["region"]):
            raise ValueError("SYNTHETIC_PUBLISHER_EVIDENCE_MISMATCH")
        group, region = item["publisher_group"], item["region"]
        if group in seen_groups or region in seen_regions:
            raise ValueError("SYNTHETIC_PUBLISHERS_NOT_INDEPENDENT")
        seen_groups.add(group)
        seen_regions.add(region)
        rows.append({
            "observation_id": "fixture-" + item["source_id"],
            "topic_id": topic_id,
            "topic_label": topic_label,
            "source_id": item["source_id"],
            "publisher_group": group,
            "region": region,
            "language": "en",
            "window_start": window_start,
            "window_end": window_end,
            "observed_at": observed_at,
            "source_url": f"https://{item['source_id']}.fixture.invalid/synthetic-only",
            "rights_status": "verified",
            "rights_evidence_sha256": _sha(original + b"\0" + terms),
            "terms_sha256": terms_hash,
            "content_sha256": original_hash,
            "publisher_group_evidence_sha256": _sha(evidence_bytes),
            "current_count": item["current_count"],
            "previous_count": item["previous_count"],
            "source_max_count": item["source_max_count"],
            "relevance": item["relevance"],
        })
    if len(rows) != 3 or len(seen_groups) != 3 or len(seen_regions) != 3:
        raise ValueError("SYNTHETIC_PUBLISHER_COVERAGE_INVALID")
    return rows


def build_profile(*, instance_id: str, source_template: dict[str, Any],
                  fixture: str = GLASS_GARDENS_FIXTURE) -> dict[str, Any]:
    """Build a paused/manual profile bound to this private fixture only."""
    if not isinstance(instance_id, str) or not instance_id.startswith("trend-synthetic-"):
        raise ValueError("SYNTHETIC_INSTANCE_ID_INVALID")
    profile = deepcopy(source_template)
    options = profile["profile_options"]
    rules = policy(version="trend-score-v2")
    files = _read_fixture(fixture)
    manifest = json.loads(files["publishers.json"])
    profile.update(instance_id=instance_id, state="paused", approval={"mode": "manual"})
    profile["topics"] = {
        "include": [manifest["topic_label"]], "exclude": [], "languages": ["en"],
    }
    terms_hash = _sha(files["terms.md"])
    original_hash = _sha(files["original.md"])
    profile["sources"] = []
    for item in manifest["publisher_records"]:
        evidence = files[item["record_file"]]
        profile["sources"].append({
            "source_id": item["source_id"], "kind": "rss",
            "url": f"https://{item['source_id']}.fixture.invalid/synthetic-only",
            "enabled": False, "publisher_group": item["publisher_group"],
            "publisher_group_evidence_hash": _sha(evidence),
            "collector": {"max_items_per_run": 1, "language_hint": "en", "full_text": False},
            "rights": {
                "status": "verified",
                "basis": "Self-authored synthetic fixture; local trend test only; no external distribution.",
                "evidence_hashes": sorted({_sha(evidence), original_hash, terms_hash}),
                "allowed_uses": ["summary"],
            },
        })
    profile["publication"]["targets"] = []
    profile["media"]["image_generation_enabled"] = False
    profile["media"]["video_generation_enabled"] = False
    options.update({key: rules[key] for key in ("weights", "ttl_seconds", "min_independent_sources", "min_regions")})
    options.update({
        "region": "global", "trend_score_version": "2", "trend_window_kind": "rolling_hour",
        "synthetic_fixture_only": True,
        "synthetic_fixture_terms_sha256": terms_hash,
        "synthetic_fixture_original_sha256": original_hash,
        "selection": {
            "max_topics": 1, "max_score_age_seconds": 3600, "cooldown_seconds": 3600,
            "min_score": "0.5", "min_confidence": "0.5", "max_per_category": 1,
            "topic_categories": {manifest["topic_id"]: "synthetic-test"},
        },
    })
    return profile


def fixture_hashes(fixture: str = GLASS_GARDENS_FIXTURE) -> dict[str, str]:
    """Stable public hashes for the exact self-authored test fixture inputs."""
    return {name: _sha(data) for name, data in _read_fixture(fixture).items()}
