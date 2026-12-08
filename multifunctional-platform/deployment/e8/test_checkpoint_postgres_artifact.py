import hashlib
import subprocess

import pytest

from checkpoint_postgres_artifact import postgres_capture_callback, verify_postgres_logical_restore


_SQL = b"-- PostgreSQL database dump\nCOPY t (id) FROM stdin;\n2\n1\n2\n\\.\nALTER TABLE t OWNER TO owner;\n"
_PIN = hashlib.sha256(_SQL).hexdigest()


def test_restore_accepts_only_copy_row_permutation():
    restored = _SQL.replace(b"2\n1\n2\n", b"1\n2\n2\n")
    proof = verify_postgres_logical_restore(
        archive_sql=_SQL, restored_sql=restored, source_fingerprint_sha256=_PIN,
    )
    assert proof["source_fingerprint_sha256"] == _PIN
    assert proof["restored_raw_sha256"] != _PIN


@pytest.mark.parametrize("old,new", [(b"2\n1\n2\n", b"1\n2\n"), (b"TO owner", b"TO guest")])
def test_restore_rejects_lost_duplicates_and_changes_outside_copy(old, new):
    with pytest.raises(ValueError, match="STORAGE_RESTORE_POSTGRES_CONTENT_MISMATCH"):
        verify_postgres_logical_restore(
            archive_sql=_SQL, restored_sql=_SQL.replace(old, new), source_fingerprint_sha256=_PIN,
        )


def test_restore_rejects_unpinned_archive():
    with pytest.raises(ValueError, match="STORAGE_RESTORE_POSTGRES_SOURCE_FINGERPRINT_MISMATCH"):
        verify_postgres_logical_restore(
            archive_sql=_SQL, restored_sql=_SQL, source_fingerprint_sha256="0" * 64,
        )


def test_postgres_capture_uses_explicit_local_docker_binding(tmp_path):
    calls = []

    def runner(argv, **kwargs):
        calls.append((argv, kwargs))
        kwargs["stdout"].write(b"-- PostgreSQL roles\n")
        return subprocess.CompletedProcess(argv, 0)

    callback = postgres_capture_callback(
        component_id="news-roles", container_id="a" * 64, archive=tmp_path,
        database=None, run=runner, environment={},
    )
    facts = callback()
    assert calls[0][0][:4] == ["docker", "--host=unix:///var/run/docker.sock", "exec", "a" * 64]
    assert calls[0][1]["env"] == {}
    assert facts["artifact_sha256"] == hashlib.sha256((tmp_path / "news-roles.sql").read_bytes()).hexdigest()


def test_postgres_capture_rejects_ambient_docker_context_before_runner(tmp_path):
    calls = []
    with pytest.raises(ValueError, match="DOCKER_LOCATOR_OVERRIDE_FORBIDDEN"):
        postgres_capture_callback(
            component_id="news-roles", container_id="a" * 64, archive=tmp_path,
            database=None, run=lambda *args, **kwargs: calls.append((args, kwargs)),
            environment={"DOCKER_CONTEXT": "remote"},
        )
    assert calls == []
