"""Provision the dedicated NEWS translation-claim login on one isolated database."""

from __future__ import annotations

import os
from pathlib import Path

from news_translation_policy import (NewsTranslationPolicyError, PostgresNewsTranslationJournal,
                                     news_translation_role_name, provision_news_translation_role)


def main() -> int:
    import argparse
    import psycopg

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance-id", required=True)
    args = parser.parse_args()
    admin_path = Path(os.environ["NEWS_TRANSLATION_ADMIN_DSN_FILE"])
    api_path = Path(os.environ["NEWS_TRANSLATION_API_DSN_FILE"])
    expected_database = os.environ["NEWS_TRANSLATION_DATABASE_NAME"]
    expected_host = os.environ["NEWS_TRANSLATION_DATABASE_HOST"]
    expected_admin_user = os.environ["NEWS_TRANSLATION_ADMIN_DATABASE_USER"]
    admin_dsn, api_dsn = admin_path.read_text(encoding="utf-8").strip(), api_path.read_text(encoding="utf-8").strip()
    if not admin_dsn or not api_dsn or any(ch in admin_dsn + api_dsn for ch in "\r\n"):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_DSN_INVALID")
    from registry import validate_database_conninfo

    admin = validate_database_conninfo(admin_dsn, expected_db=expected_database,
                                       expected_host=expected_host, expected_user=expected_admin_user)
    role_name = news_translation_role_name(args.instance_id)
    api = validate_database_conninfo(api_dsn, expected_db=expected_database,
                                     expected_host=expected_host, expected_user=role_name)
    if (not admin.get("password") or not api.get("password")
            or admin["password"] == api["password"]):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_ROLE_CREDENTIAL_INVALID")
    with psycopg.connect(admin_dsn) as connection:
        PostgresNewsTranslationJournal(lambda: psycopg.connect(admin_dsn)).initialize()
        actual = provision_news_translation_role(connection, instance_id=args.instance_id,
                                                  password=api["password"])
    if actual != role_name:
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_ROLE_NAME_MISMATCH")
    print("NEWS_TRANSLATION_ROLE_READY:" + role_name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
