"""Pass scoped dispatcher cancellation to its Linux browser subprocess."""

import os
import re
import select
import stat
import sys
import threading

from .config import AgentError


STOP_FD_ENV = "NEWS_MAX_STOP_READER_FD"


class MaxDispatchStop(threading.Event):
    def __init__(self):
        if not sys.platform.startswith("linux"):
            raise AgentError("NEWS_MAX_STOP_FENCE_UNAVAILABLE", 409)
        super().__init__()
        self.reader_fd, self._writer_fd = os.pipe()

    def set(self):
        descriptor = self._writer_fd
        self._writer_fd = None
        if descriptor is not None:
            os.close(descriptor)
            super().set()

    def close(self):
        self.set()
        os.close(self.reader_fd)


def require_max_dispatch_running():
    """EOF means SIGTERM was received or the parent process exited."""
    descriptor = os.environ.get(STOP_FD_ENV, "")
    if not re.fullmatch(r"[0-9]{1,9}", descriptor):
        raise AgentError("NEWS_MAX_STOP_FENCE_UNAVAILABLE", 409)
    fd = int(descriptor)
    try:
        if not stat.S_ISFIFO(os.fstat(fd).st_mode):
            raise ValueError
        if select.select([fd], [], [], 0)[0]:
            raise AgentError("NEWS_DISPATCH_STOP_REQUESTED", 409)
    except (OSError, ValueError):
        raise AgentError("NEWS_MAX_STOP_FENCE_UNAVAILABLE", 409) from None
