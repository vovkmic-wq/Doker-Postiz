"""Install bounded finance-view grants for an existing instance login in its store."""

import argparse
import re
from pathlib import Path

import psycopg
from psycopg import sql


TABLES = {
    "events": (
        ("editorial_news", "observations", None),
        (
            "editorial_news",
            "source_poll_events",
            ("instance_id", "source_id", "created_at", "error_code"),
        ),
    ),
    "facts": (("editorial_finance", "facts", None),),
}


def role_for(instance):
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance):
        raise ValueError("INVALID_INSTANCE")
    return "finance_view_" + instance.replace("-", "_")


def provision(connection, instance, store):
    """Existing grants to application writers require the operator's own RLS policy."""
    role = role_for(instance)
    r = sql.Identifier(role)
    with connection.transaction():
        connection.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("finance-view:" + role,)
        )
        flags = connection.execute(
            "SELECT rolcanlogin,rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication "
            "OR EXISTS(SELECT 1 FROM pg_auth_members WHERE member=pg_roles.oid) FROM pg_roles WHERE rolname=%s",
            (role,),
        ).fetchone()
        if flags != (True, False):
            raise ValueError("DEDICATED_UNPRIVILEGED_LOGIN_REQUIRED")
        for schema, table, columns in TABLES[store]:
            owns_or_can_create = connection.execute(
                "SELECT has_schema_privilege(%s,%s,'CREATE') OR EXISTS(SELECT 1 FROM pg_database "
                "WHERE datname=current_database() AND pg_get_userbyid(datdba)=%s)",
                (role, schema, role),
            ).fetchone()[0]
            if owns_or_can_create:
                raise ValueError("DEDICATED_UNPRIVILEGED_LOGIN_REQUIRED")
            relation = sql.Identifier(schema, table)
            reg = schema + "." + table
            state = connection.execute(
                "SELECT relrowsecurity, relowner=(SELECT oid FROM pg_roles WHERE rolname=%s), "
                "EXISTS(SELECT 1 FROM aclexplode(relacl) a WHERE a.grantee<>relowner), "
                "EXISTS(SELECT 1 FROM pg_attribute att, LATERAL aclexplode(att.attacl) a "
                "WHERE att.attrelid=pg_class.oid AND a.grantee<>relowner) FROM pg_class WHERE oid=%s::regclass",
                (role, reg),
            ).fetchone()
            if state[1] or (not state[0] and (state[2] or state[3])):
                raise ValueError("CONFIGURE_EXISTING_WRITER_RLS_BEFORE_READER")
            if connection.execute(
                "SELECT has_any_column_privilege(%s,%s,'INSERT, UPDATE, REFERENCES') OR "
                "has_table_privilege(%s,%s,'DELETE, TRUNCATE, TRIGGER')",
                (role, reg, role, reg),
            ).fetchone()[0]:
                raise ValueError("WRITER_ROLE_REJECTED")
            if (
                columns
                and connection.execute(
                    "SELECT EXISTS(SELECT 1 FROM pg_attribute WHERE attrelid=%s::regclass AND attnum>0 "
                    "AND NOT attisdropped AND NOT(attname=ANY(%s)) AND has_column_privilege(%s,attrelid,attname,'SELECT'))",
                    (reg, list(columns), role),
                ).fetchone()[0]
            ):
                raise ValueError("POLL_JOURNAL_GRANT_TOO_BROAD")
            if not state[0]:
                connection.execute(
                    sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(relation)
                )
            for policy_type, prefix in (("PERMISSIVE", "a"), ("RESTRICTIVE", "r")):
                # The restrictive predicate also applies when another permissive PUBLIC policy exists.
                policy = sql.Identifier(prefix + "_" + role)
                connection.execute(
                    sql.SQL("DROP POLICY IF EXISTS {} ON {}").format(policy, relation)
                )
                connection.execute(
                    sql.SQL(
                        "CREATE POLICY {} ON {} AS {} FOR SELECT TO {} USING (instance_id = {})"
                    ).format(policy, relation, sql.SQL(policy_type), r, sql.Literal(instance))
                )
            connection.execute(
                sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(schema), r)
            )
            fields = (
                sql.SQL("")
                if columns is None
                else sql.SQL("({})").format(sql.SQL(",").join(map(sql.Identifier, columns)))
            )
            connection.execute(sql.SQL("GRANT SELECT {} ON {} TO {}").format(fields, relation, r))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--store", choices=TABLES, required=True)
    parser.add_argument("--admin-dsn-file", required=True, type=Path)
    args = parser.parse_args()
    with psycopg.connect(args.admin_dsn_file.read_text().strip()) as db:
        provision(db, args.instance, args.store)
