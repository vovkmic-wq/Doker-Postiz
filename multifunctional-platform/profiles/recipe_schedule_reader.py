"""Bounded read-only schedule projection from the recipe instance's C03 service."""

from pathlib import Path

from recept_http import ReceptHTTPClient


def read_page(client, kind, cursor):
    query = {"kind": kind, "limit": 25}
    if cursor:
        query["cursor"] = cursor
    result = client.post("state.list", query)
    entries = []
    for entry in result["entries"]:
        if entry["kind"] != kind:
            raise ValueError("C03_VIEW_KIND_MISMATCH")
        record = entry["record"]
        if kind == "reserve":
            if entry["id"] != record["reserve_id"]:
                raise ValueError("C03_VIEW_ID_MISMATCH")
            entries.append(
                {
                    k: record[k]
                    for k in (
                        "reserve_id",
                        "recipe_id",
                        "recipe_revision",
                        "ready_at",
                        "expires_at",
                        "state",
                    )
                }
            )
        elif record["publication_type"] == "recipe":
            if entry["id"] != record["slot_id"]:
                raise ValueError("C03_VIEW_ID_MISMATCH")
            entries.append(
                {
                    k: record[k]
                    for k in (
                        "slot_id",
                        "logical_id",
                        "schedule_at",
                        "timezone",
                        "targets",
                        "state",
                    )
                }
            )
    return {"entries": entries, "next_cursor": result.get("next_cursor")}


def configured_reader(environment):
    path = environment.get("RECIPE_SCHEDULE_TOKEN_FILE")
    if not path:
        return None
    token = Path(path).read_text(encoding="utf-8").strip()
    if len(token) < 32 or any(c.isspace() for c in token):
        raise ValueError("RECIPE_SCHEDULE_CREDENTIAL_INVALID")

    def read(kind, cursor):
        client = ReceptHTTPClient(
            role="S01",
            services={"state-store": "http://state-store:18003"},
            tokens={"editorial-api": token},
            timeout=3,
        )
        try:
            return read_page(client, kind, cursor)
        finally:
            client.close()

    return read
