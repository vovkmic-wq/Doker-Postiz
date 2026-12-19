"""Prepare a fresh story for the isolated E8 two-route transport check."""

import argparse
import json
from pathlib import Path

from sqlalchemy import select
from max_postiz_agent.collectors import Item
from max_postiz_agent.config import Settings
from max_postiz_agent.db import Database, Material, now
from max_postiz_agent.service import Service


def prepare(root):
    settings = Settings.load(root)
    if settings.app["opencode"]["adapter_mode"] != "fake" or settings.app["max"]["adapter_mode"] != "fake":
        raise ValueError("SOAK_TRANSPORT_FIXTURE_REQUIRED")
    database = Database(settings)
    if not (database.engine.url.database or "").endswith("_fixture"):
        raise ValueError("SOAK_DATABASE_NOT_DISPOSABLE")
    service = Service(settings, database)
    try:
        if settings.source("feed-00")["endpoint"] != "https://93.184.216.34/news/replay/00":
            raise ValueError("SOAK_TRANSPORT_SOURCE_INVALID")
        url = "https://93.184.216.34/materials/transport-fixture"
        service.ingest("feed-00", [Item("transport-fixture", "Новости тестовой обсерватории",
                       "Тестовая обсерватория проверила свой телескоп и передала сводку в редакцию.",
                       url, now(), "ru")])
        with database.session() as session:
            story = session.scalars(select(Material.story_id).where(Material.url == url)).one()
        return service.edit_story("main", story)
    finally:
        service.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    print(json.dumps({"draft_id": prepare(parser.parse_args().root)}))
