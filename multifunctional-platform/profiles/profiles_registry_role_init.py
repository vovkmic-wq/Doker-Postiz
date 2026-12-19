"""Provision one per-instance PostgreSQL login for the profile control API."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re

from registry import (RegistryError, api_role_name, metrics_role_name,
                      poll_admission_issuer_role_name, poll_worker_role_name,
                      provision_instance_api_role, provision_instance_metrics_role,
                      provision_instance_poll_admission_issuer_role,
                      provision_instance_poll_worker_role,
                      validate_database_conninfo)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance-id", required=True)
    args = parser.parse_args()
    import psycopg

    instance_id = args.instance_id
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise ValueError("INSTANCE_ID_INVALID")
    admin_file = Path(os.environ["PROFILE_CONTROL_ADMIN_DATABASE_URL_FILE"])
    api_file = Path(os.environ["PROFILE_CONTROL_API_DATABASE_URL_FILE"])
    worker_file = Path(os.environ["PROFILE_CONTROL_POLL_WORKER_DATABASE_URL_FILE"])
    metrics_file = Path(os.environ["PROFILE_CONTROL_METRICS_DATABASE_URL_FILE"])
    issuer_file = Path(os.environ["PROFILE_CONTROL_POLL_ADMISSION_ISSUER_DATABASE_URL_FILE"])
    admin_dsn = admin_file.read_text(encoding="utf-8").strip()
    api_dsn = api_file.read_text(encoding="utf-8").strip()
    worker_dsn = worker_file.read_text(encoding="utf-8").strip()
    metrics_dsn = metrics_file.read_text(encoding="utf-8").strip()
    issuer_dsn = issuer_file.read_text(encoding="utf-8").strip()
    if not admin_dsn or "\n" in admin_dsn or "\r" in admin_dsn:
        raise ValueError("PROFILE_CONTROL_ADMIN_SECRET_INVALID")
    if not api_dsn or "\n" in api_dsn or "\r" in api_dsn:
        raise ValueError("PROFILE_CONTROL_API_SECRET_INVALID")
    if not worker_dsn or "\n" in worker_dsn or "\r" in worker_dsn:
        raise ValueError("PROFILE_CONTROL_POLL_WORKER_SECRET_INVALID")
    if not metrics_dsn or "\n" in metrics_dsn or "\r" in metrics_dsn:
        raise ValueError("PROFILE_CONTROL_METRICS_SECRET_INVALID")
    if not issuer_dsn or "\n" in issuer_dsn or "\r" in issuer_dsn:
        raise ValueError("PROFILE_CONTROL_POLL_ADMISSION_ISSUER_SECRET_INVALID")
    expected_db = os.environ["PROFILE_CONTROL_DATABASE_NAME"]
    expected_host = os.environ["PROFILE_CONTROL_DATABASE_HOST"]
    try:
        parsed_admin = validate_database_conninfo(
            admin_dsn, expected_db=expected_db, expected_host=expected_host,
            expected_user="profile_control",
        )
    except RegistryError as error:
        raise ValueError("PROFILE_CONTROL_ADMIN_" + error.code) from None
    role_name = api_role_name(instance_id)
    worker_name = poll_worker_role_name(instance_id)
    metrics_name = metrics_role_name(instance_id)
    issuer_name = poll_admission_issuer_role_name(instance_id)
    try:
        parsed_api = validate_database_conninfo(
            api_dsn, expected_db=expected_db, expected_host=expected_host,
            expected_user=role_name,
        )
    except RegistryError as error:
        raise ValueError("PROFILE_CONTROL_API_" + error.code) from None
    password = parsed_api.get("password", "")
    try:
        parsed_worker = validate_database_conninfo(
            worker_dsn, expected_db=expected_db, expected_host=expected_host,
            expected_user=worker_name,
        )
    except RegistryError as error:
        raise ValueError("PROFILE_CONTROL_POLL_WORKER_" + error.code) from None
    worker_password = parsed_worker.get("password", "")
    try:
        parsed_metrics = validate_database_conninfo(
            metrics_dsn, expected_db=expected_db, expected_host=expected_host,
            expected_user=metrics_name,
        )
    except RegistryError as error:
        raise ValueError("PROFILE_CONTROL_METRICS_" + error.code) from None
    metrics_password = parsed_metrics.get("password", "")
    try:
        parsed_issuer = validate_database_conninfo(
            issuer_dsn, expected_db=expected_db, expected_host=expected_host,
            expected_user=issuer_name,
        )
    except RegistryError as error:
        raise ValueError("PROFILE_CONTROL_POLL_ADMISSION_ISSUER_" + error.code) from None
    issuer_password = parsed_issuer.get("password", "")
    admin_password = parsed_admin.get("password", "")
    if (not admin_password or len({admin_password, password, worker_password,
                                   metrics_password, issuer_password}) != 5):
        raise ValueError("PROFILE_CONTROL_API_CREDENTIAL_MUST_DIFFER_FROM_ADMIN")
    with psycopg.connect(admin_dsn) as connection:
        actual = provision_instance_api_role(
            connection, instance_id=instance_id, password=password
        )
        actual_worker = provision_instance_poll_worker_role(
            connection, instance_id=instance_id, password=worker_password
        )
        actual_metrics = provision_instance_metrics_role(
            connection, instance_id=instance_id, password=metrics_password
        )
        actual_issuer = provision_instance_poll_admission_issuer_role(
            connection, instance_id=instance_id, password=issuer_password
        )
    if actual != role_name:
        raise RuntimeError("PROFILE_CONTROL_API_ROLE_MISMATCH")
    if actual_worker != worker_name:
        raise RuntimeError("PROFILE_CONTROL_POLL_WORKER_ROLE_MISMATCH")
    if actual_metrics != metrics_name:
        raise RuntimeError("PROFILE_CONTROL_METRICS_ROLE_MISMATCH")
    if actual_issuer != issuer_name:
        raise RuntimeError("PROFILE_CONTROL_POLL_ADMISSION_ISSUER_ROLE_MISMATCH")
    print("PROFILE_CONTROL_ROLES_READY:" + role_name + ":" + worker_name + ":" + metrics_name
          + ":" + issuer_name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
