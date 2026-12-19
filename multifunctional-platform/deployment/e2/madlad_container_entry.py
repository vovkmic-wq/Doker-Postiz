"""Adapt the pinned MADLAD gateway to an isolated Compose model network."""

import importlib.util
from pathlib import Path
import sys


PEER_PROPS = ("http://qwen:8083/props", "http://ministral:8083/props")
LISTEN_ADDRESS = ("0.0.0.0", 18099)  # noqa: S104 - private AI Docker network only
SERVICE_PATH = Path("/opt/models/madlad_service.py")


def configure(service):
    service.PEER_PROPS = PEER_PROPS
    parent = service.ThreadingHTTPServer

    class InternalHTTPServer(parent):
        def __init__(self, _address, handler, *args, **kwargs):
            super().__init__(LISTEN_ADDRESS, handler, *args, **kwargs)

    service.ThreadingHTTPServer = InternalHTTPServer


def main():
    spec = importlib.util.spec_from_file_location("pinned_madlad_service", SERVICE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("MADLAD_SERVICE_UNAVAILABLE")
    service = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = service
    spec.loader.exec_module(service)
    configure(service)
    service.main()


if __name__ == "__main__":
    main()
