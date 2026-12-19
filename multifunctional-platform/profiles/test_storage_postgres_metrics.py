from unittest.mock import MagicMock

import pytest

import storage_postgres_metrics as metrics


def test_collects_one_wal_sample_and_scopes_each_database():
    connect = MagicMock()
    cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [
        ("observer", "observer", "first", 123, False, False, False),
        (1024,),
        (4096,),
        ("observer", "observer", "second", 123, False, False, False),
        (8192,),
    ]
    cursor.fetchall.side_effect = [[("public.first_table", 2048)], [("public.second_table", 4096)]]
    rows = metrics.collect_postgres_metrics(
        cluster_id="cluster", system_identifier=123, role="observer", databases=["first", "second"],
        connect=connect,
    )
    assert [row["database_bytes"] for row in rows] == [4096, 8192]
    assert [row["wal_bytes"] for row in rows] == [1024, 1024]
    assert [row["relations"][0]["name"] for row in rows] == ["public.first_table", "public.second_table"]
    queries = [call.args[0] for call in cursor.execute.call_args_list]
    assert queries == [
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY",
        metrics._SESSION, metrics._WAL, metrics._DATABASE, metrics._RELATIONS,
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY",
        metrics._SESSION, metrics._DATABASE, metrics._RELATIONS,
    ]


@pytest.mark.parametrize("scope", [
    ("other", "other", "first", 123, False, False, False),
    ("observer", "observer", "other", 123, False, False, False),
    ("observer", "observer", "first", 234, False, False, False),
    ("observer", "observer", "first", 123, True, False, False),
    ("observer", "observer", "first", 123, False, True, False),
    ("observer", "observer", "first", 123, False, False, True),
])
def test_refuses_unexpected_sessions_before_measuring(scope):
    connect = MagicMock()
    cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = scope
    with pytest.raises(ValueError, match="STORAGE_POSTGRES_SCOPE_MISMATCH"):
        metrics.collect_postgres_metrics(
            cluster_id="cluster", system_identifier=123, role="observer", databases=["first"],
            connect=connect,
        )
    assert cursor.execute.call_count == 2
