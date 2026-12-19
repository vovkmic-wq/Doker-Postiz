"""Recheck NEWS source links in a dedicated read-only PostgreSQL transaction."""

import re
from typing import Any

from retention_proposal import preflight_retention_review_proposal


_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
_SHA = re.compile(r"[a-f0-9]{64}")


def read_news_raw_reference_state(
    connection, *, expected_database: str, instance_id: str, asset: dict[str, Any],
    receipt_id: str, byte_length: int,
) -> dict[str, int | str]:
    """Find exact, unresolved legacy, and conflicting links for one C05 revision."""
    if (not isinstance(expected_database, str) or not expected_database
            or not isinstance(instance_id, str) or not _ID.fullmatch(instance_id)
            or not isinstance(asset, dict) or set(asset) != {"asset_id", "revision", "sha256"}
            or not isinstance(asset["asset_id"], str) or not _ID.fullmatch(asset["asset_id"])
            or not isinstance(asset["sha256"], str) or not _SHA.fullmatch(asset["sha256"])
            or type(asset["revision"]) is not int or not 1 <= asset["revision"] <= 2**63 - 1
            or not isinstance(receipt_id, str) or not _ID.fullmatch(receipt_id)
            or type(byte_length) is not int or not 0 <= byte_length <= 2**63 - 1):
        raise ValueError("NEWS_RAW_REFERENCE_SCOPE_INVALID")
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_setting('transaction_read_only')")
        if cursor.fetchone() != (expected_database, "on"):
            raise ValueError("NEWS_RAW_REFERENCE_DATABASE_SCOPE_INVALID")
        cursor.execute(
            "SELECT count(*), count(*) FILTER (WHERE raw_asset_revision IS NULL), "
            "count(*) FILTER (WHERE raw_asset_revision IS NOT NULL AND raw_sha256=%s "
            "AND raw_size_bytes=%s AND raw_receipt_id=%s), "
            "pg_catalog.row_security_active('editorial_news.source_observations'::pg_catalog.regclass) "
            "FROM editorial_news.source_observations "
            "WHERE instance_id=%s AND raw_asset_id=%s "
            "AND (raw_asset_revision=%s OR raw_asset_revision IS NULL)",
            (asset["sha256"], byte_length, receipt_id, instance_id, asset["asset_id"], asset["revision"]),
        )
        total, legacy, exact, row_security_active = cursor.fetchone()
        if row_security_active is not False:
            raise ValueError("NEWS_RAW_REFERENCE_VISIBILITY_UNPROVEN")
    conflicts = total - legacy - exact
    return {
        "state": "links_present" if total else "no_observation_link",
        "exact": exact,
        "legacy_unresolved": legacy,
        "conflicting": conflicts,
    }


def preflight_news_archive_review(
    proposal, policy, record, archive_proof, storage_report, *, current_record_revision,
    connection, expected_database, archive_store, archive_principal, now=None,
):
    """Recheck the sealed C05 package and current NEWS observations for one proposal."""
    preflight = preflight_retention_review_proposal(
        proposal, policy, record, archive_proof, storage_report,
        current_record_revision=current_record_revision, now=now,
    )
    if proposal["profile"] != "news":
        raise ValueError("NEWS_RAW_REFERENCE_SCOPE_INVALID")
    checkpoint = archive_store.verify_import_checkpoint(
        archive_principal, checkpoint_id=archive_proof["archive_checkpoint_id"],
        manifest_sha256=archive_proof["archive_manifest_sha256"], total_revisions=1,
        expected_asset=archive_proof["asset"],
    )
    asset = checkpoint["asset_record"]
    if asset["byte_length"] != proposal["byte_length"]:
        raise ValueError("NEWS_RAW_REFERENCE_ARCHIVE_IDENTITY_INVALID")
    links = read_news_raw_reference_state(
        connection, expected_database=expected_database, instance_id=proposal["instance_id"],
        asset=asset["asset"], receipt_id=asset["receipt_id"], byte_length=asset["byte_length"],
    )
    return {
        **preflight,
        "schema": "news-retention-reference-preflight-v1",
        "state": "news_source_retained" if links["state"] == "links_present" else "news_references_checked",
        "news_observation_links": links,
    }
