"""The files each pytest context reads, credited through an audit hook on `open` and `sqlite3.connect`."""

import os
import sys
from urllib.parse import unquote

__all__ = ["ReadRecorder"]

_WRITE_MODE_CHARS = frozenset("wax+")
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_READ_EVENTS = frozenset({"open", "sqlite3.connect"})


class ReadRecorder:
    def __init__(self) -> None:
        self._context = ""
        self._reads: dict[str, dict[str, None]] = {}

    @property
    def current(self) -> str:
        return self._context

    @property
    def reads(self) -> dict[str, tuple[str, ...]]:
        return {context: tuple(paths) for context, paths in self._reads.items()}

    def switch(self, context: str) -> None:
        self._context = context

    def install(self) -> None:
        sys.addaudithook(self.observe)

    def observe(self, event: str, args: tuple) -> None:
        if event not in _READ_EVENTS or not args:
            return
        path = _path_of(event, args[0])
        if path is None or _is_write(args[1:]):
            return
        self._reads.setdefault(self._context, {})[path] = None


def _path_of(event: str, value: object) -> str | None:
    """The absolute path an `open` or `sqlite3.connect` target names at the event; a file descriptor is not a path."""
    if not isinstance(value, (str, bytes, os.PathLike)):
        return None
    path = os.fsdecode(value)
    if event == "sqlite3.connect" and path.startswith("file:"):
        path = _sqlite_path(path)
    return _absolute(path)


def _absolute(path: str) -> str | None:
    """The path itself when absolute, else joined to the working directory now; None when that directory is gone."""
    if os.path.isabs(path):
        return path
    try:
        return os.path.join(os.getcwd(), path)
    except OSError:
        return None


def _sqlite_path(uri: str) -> str:
    """The file a `file:` URI names: its path without the authority, the query, or percent-escapes."""
    location = uri.removeprefix("file:").partition("?")[0]
    if location.startswith("//"):
        location = "/" + location[2:].partition("/")[2]
    return unquote(location)


def _is_write(mode_and_flags: tuple) -> bool:
    """Whether an `open` audit event opens for writing: by mode string, or by os.open flags when there is none."""
    mode = mode_and_flags[0] if mode_and_flags else "r"
    if isinstance(mode, str):
        return not _WRITE_MODE_CHARS.isdisjoint(mode)
    flags = mode_and_flags[1] if len(mode_and_flags) > 1 else None
    return isinstance(flags, int) and bool(flags & _WRITE_FLAGS)
