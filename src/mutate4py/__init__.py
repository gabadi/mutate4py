"""Package init: configures the "mutate4py" logger once, at import time, for every entry point."""

import logging
import sys

_LOG_FORMAT = "%(message)s"


class _MaxLevelFilter(logging.Filter):
    """Caps a handler at max_level (inclusive) — Handler.setLevel only sets a floor."""

    def __init__(self, max_level: int) -> None:
        super().__init__()
        self.max_level = max_level

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno <= self.max_level


class _LiveStreamHandler(logging.StreamHandler):
    """Stream handler that looks up sys.stdout or sys.stderr at each emit."""

    def __init__(self, stream_attr: str) -> None:
        logging.Handler.__init__(self)
        self._stream_attr = stream_attr

    @property
    def stream(self):
        return getattr(sys, self._stream_attr)

    @stream.setter
    def stream(self, value) -> None:
        pass


def _configure_logging() -> None:
    logger = logging.getLogger("mutate4py")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.handlers.clear()

    stdout_handler = _LiveStreamHandler("stdout")
    stdout_handler.setLevel(logging.INFO)
    stdout_handler.addFilter(_MaxLevelFilter(logging.INFO))
    stdout_handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    logger.addHandler(stdout_handler)

    stderr_handler = _LiveStreamHandler("stderr")
    stderr_handler.setLevel(logging.WARNING)
    stderr_handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    logger.addHandler(stderr_handler)


_configure_logging()
