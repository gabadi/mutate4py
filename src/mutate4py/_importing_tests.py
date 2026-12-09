"""The Importing tests of each source file: the test files whose import closure reaches it.

Pure: a MeasureRecord and source paths in, plain values out. The recorder that
captures the import calls runs inside the session and only appends them; what
they mean is decided here, where unit tests reach it.
"""

import os
from collections.abc import Iterable, Mapping

from mutate4py._measure_record import ImportEdge, MeasureRecord

__all__ = ["ALL", "AllTests", "importing_tests"]


class AllTests:
    def __repr__(self) -> str:
        return "ALL"


ALL = AllTests()
"""Every collected test file: a source that no test file can be shown to reach."""


def importing_tests(record: MeasureRecord, sources: Iterable[str]) -> dict[str, "frozenset[str] | AllTests"]:
    """Each source (canonical path) to the rootdir-relative test files that reach it, or ALL."""
    graph = _ImportGraph(record)
    return {_real(source): graph.importing(_real(source)) for source in sources}


class _ImportGraph:
    def __init__(self, record: MeasureRecord) -> None:
        self._rootdir = _real(record.rootdir)
        self._test_files = {_real(path) for path in record.test_files}
        self._conftests = {_real(path) for path in record.conftests}
        self._session_roots = {_real(path) for path in record.session_roots}
        self._unattributed: set[str] = set()
        self._importers: dict[str, set[str]] = {}
        for edge in record.imports:
            for target in _targets(edge, record.module_paths):
                if edge.importer is None:
                    self._unattributed.add(target)
                elif _real(edge.importer) != target:
                    self._importers.setdefault(target, set()).add(_real(edge.importer))

    def importing(self, source: str) -> "frozenset[str] | AllTests":
        tests: set[str] = set()
        seen: set[str] = set()
        stack = [source]
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            if current in self._test_files:
                tests.add(self._relative(current))
            elif current in self._conftests:
                tests.update(self._relative(test) for test in self._test_files if _under(test, current))
            else:
                importers = self._importers.get(current, set())
                if not importers or current in self._unattributed or current in self._session_roots:
                    return ALL
                stack.extend(importers)
        return frozenset(tests)

    def _relative(self, path: str) -> str:
        return os.path.relpath(path, self._rootdir)


def _targets(edge: ImportEdge, module_paths: Mapping[str, str]) -> set[str]:
    return {_real(module_paths[name]) for name in _imported_names(edge, module_paths) if name in module_paths}


def _imported_names(edge: ImportEdge, module_paths: Mapping[str, str]) -> set[str]:
    """The module names an import executes or binds: the imported module and its parent packages,
    the submodules named in a from-import, and for a plain dotted import the whole top package,
    since a later attribute access can reach any of its modules."""
    absolute = _absolute(edge)
    if absolute is None:
        return set()
    parts = absolute.split(".")
    if edge.via == "import" and not edge.level and not edge.fromlist and len(parts) > 1:
        top = parts[0]
        return {name for name in module_paths if name == top or name.startswith(top + ".")}
    names = {".".join(parts[:depth]) for depth in range(1, len(parts) + 1)}
    if "*" in edge.fromlist:
        names.update(name for name in module_paths if name.startswith(absolute + "."))
    names.update(f"{absolute}.{item}" for item in edge.fromlist if item != "*")
    return names


def _absolute(edge: ImportEdge) -> str | None:
    """The absolute module name an import asks for, resolved as Python resolves it:
    a relative name against its package. An import_module name carries its dots in the name."""
    name, level = edge.name, edge.level
    if edge.via == "import_module" and name.startswith("."):
        stripped = name.lstrip(".")
        name, level = stripped, len(name) - len(stripped)
    if not level:
        return name
    if not edge.package:
        return None
    base = edge.package.rsplit(".", level - 1)[0]
    return f"{base}.{name}" if name else base


def _under(test_file: str, conftest: str) -> bool:
    return test_file.startswith(os.path.dirname(conftest) + os.sep)


def _real(path: str) -> str:
    return os.path.realpath(path)
