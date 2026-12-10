"""The files each pytest context opens for reading, credited through an audit hook on `open`."""

import os
import sys

__all__ = ["ReadRecorder"]

_WRITE_MODE_CHARS = frozenset("wax+")
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_NOT_DATA_SUFFIXES = (".py", ".pyc")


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

    def switch(self, context: str) -> str:
        previous, self._context = self._context, context
        return previous

    def install(self) -> None:
        sys.addaudithook(self.observe)

    def observe(self, event: str, args: tuple) -> None:
        if event != "open" or not args:
            return
        path = _path_of(args[0])
        if path is None or _is_write(args[1:]) or path.endswith(_NOT_DATA_SUFFIXES):
            return
        self._reads.setdefault(self._context, {})[path] = None


def _path_of(value: object) -> str | None:
    """The str path of an `open` target; a file descriptor is not a path."""
    if isinstance(value, (str, bytes, os.PathLike)):
        return os.fsdecode(value)
    return None


def _is_write(mode_and_flags: tuple) -> bool:
    """Whether an `open` audit event opens for writing: by mode string, or by os.open flags when there is none."""
    mode = mode_and_flags[0] if mode_and_flags else "r"
    if isinstance(mode, str):
        return not _WRITE_MODE_CHARS.isdisjoint(mode)
    flags = mode_and_flags[1] if len(mode_and_flags) > 1 else None
    return isinstance(flags, int) and bool(flags & _WRITE_FLAGS)
