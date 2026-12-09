import builtins
import importlib
import sys

from mutate4py._measure_record import ImportEdge

__all__ = ["ImportRecorder"]


class ImportRecorder:
    def __init__(self) -> None:
        self._seen: dict[ImportEdge, None] = {}
        self._real_import = builtins.__import__
        self._real_import_module = importlib.import_module

    @property
    def edges(self) -> tuple[ImportEdge, ...]:
        return tuple(self._seen)

    def install(self) -> None:
        builtins.__import__ = self._record_import
        importlib.import_module = self._record_import_module

    def _record_import(self, name, globals=None, locals=None, fromlist=(), level=0):
        caller = sys._getframe(1).f_globals
        edge = ImportEdge(_file(caller), caller.get("__package__"), name, level, tuple(fromlist or ()), "import")
        self._seen[edge] = None
        return self._real_import(name, globals, locals, fromlist, level)

    def _record_import_module(self, name, package=None):
        caller = sys._getframe(1).f_globals
        self._seen[ImportEdge(_file(caller), package, name, 0, (), "import_module")] = None
        return self._real_import_module(name, package)


def _file(caller: dict) -> str | None:
    path = caller.get("__file__")
    return path if isinstance(path, str) else None
