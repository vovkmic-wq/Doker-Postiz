import pytest

import check_e3_search_restore as search


@pytest.mark.parametrize("pinned_uuid", ["captured", "different"])
def test_visibility_restore_checks_uuid_before_post(monkeypatch, pinned_uuid):
    calls = []

    def api(_cid, path, *, method="GET", body=None):
        calls.append((path, method, body))
        if path == "_alias":
            return {}
        if path == "_snapshot/rehearsal/before":
            return {"snapshots": [{"uuid": "captured", "state": "SUCCESS", "indices": [search.INDEX]}]}
        return {"snapshot": {"indices": [search.INDEX], "shards": {"successful": 1, "failed": 0}}}

    monkeypatch.setattr(search, "api", api)
    if pinned_uuid == "captured":
        search.restore_visibility("target", snapshot_uuid=pinned_uuid, expected_shards=1)
        assert calls[-1][1] == "POST"
    else:
        with pytest.raises(ValueError, match="E8_SEARCH_SNAPSHOT_IDENTITY_MISMATCH"):
            search.restore_visibility("target", snapshot_uuid=pinned_uuid, expected_shards=1)
        assert not any(method == "POST" for _, method, _ in calls)
    assert calls[1][2]["settings"]["readonly"] is True


def test_visibility_restore_refuses_existing_index(monkeypatch):
    def api(_cid, path, **_):
        assert path == "_alias"
        return {search.INDEX: {}}

    monkeypatch.setattr(search, "api", api)
    with pytest.raises(ValueError, match="E8_SEARCH_EMPTY_TARGET_REQUIRED"):
        search.restore_visibility("target", snapshot_uuid="captured", expected_shards=1)
