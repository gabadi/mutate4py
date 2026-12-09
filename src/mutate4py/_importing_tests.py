import os
from collections.abc import Iterable, Mapping

from mutate4py._measure_record import ImportEdge, MeasureRecord

__all__ = ["ALL", "AllTests", "importing_tests"]


class AllTests:
    def __repr__(self) -> str:
        return "ALL"


ALL = AllTests()


def importing_tests(record: MeasureRecord, sources: Iterable[str]) -> dict[str, "frozenset[str] | AllTests"]:
    graph = _ImportGraph(record)
    return {_real(source): graph.importing(_real(source)) for source in sources}


class _ImportGraph:
    def __init__(self, record: MeasureRecord) -> None:
        self._rootdir = _real(record.rootdir)
        self._test_files = _reals(record.test_files)
        self._conftests = _reals(record.conftests)
        self._session_roots = _reals(record.session_roots)
        self._importers, self._unattributed = _index_imports(record)

    def importing(self, source: str) -> "frozenset[str] | AllTests":
        entries = self._first_test_files_above(source)
        if entries is None:
            return ALL
        tests: set[str] = set()
        for entry in entries:
            tests |= self._tests_reaching(entry)
        return frozenset(tests)

    def _first_test_files_above(self, source: str) -> set[str] | None:
        entries: set[str] = set()
        seen: set[str] = set()
        stack = [source]
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            if self._is_test_owned(current):
                entries.add(current)
            elif self._reached_for_all(current):
                return None
            else:
                stack.extend(self._importers[current])
        return entries

    def _tests_reaching(self, entry: str) -> set[str]:
        tests: set[str] = set()
        seen: set[str] = set()
        stack = [entry]
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            tests |= self._named_by(current)
            stack.extend(self._test_owned_importers(current))
        return tests

    def _named_by(self, module: str) -> set[str]:
        named: set[str] = set()
        if module in self._test_files:
            named.add(self._relative(module))
        if module in self._conftests:
            named |= self._under_conftest(module)
        return named

    def _test_owned_importers(self, module: str) -> set[str]:
        return {importer for importer in self._importers.get(module, ()) if self._is_test_owned(importer)}

    def _is_test_owned(self, module: str) -> bool:
        return module in self._test_files or module in self._conftests

    def _reached_for_all(self, module: str) -> bool:
        return module not in self._importers or module in self._unattributed or module in self._session_roots

    def _under_conftest(self, conftest: str) -> set[str]:
        return {self._relative(test) for test in self._test_files if _under(test, conftest)}

    def _relative(self, path: str) -> str:
        return os.path.relpath(path, self._rootdir)


def _index_imports(record: MeasureRecord) -> tuple[dict[str, set[str]], set[str]]:
    importers: dict[str, set[str]] = {}
    unattributed: set[str] = set()
    for edge in record.imports:
        for target in _targets(edge, record.module_paths):
            if edge.importer is None:
                unattributed.add(target)
            elif _real(edge.importer) != target:
                importers.setdefault(target, set()).add(_real(edge.importer))
    return importers, unattributed


def _targets(edge: ImportEdge, module_paths: Mapping[str, str]) -> set[str]:
    return {_real(module_paths[name]) for name in _imported_names(edge, module_paths) if name in module_paths}


def _imported_names(edge: ImportEdge, module_paths: Mapping[str, str]) -> set[str]:
    absolute = _absolute(edge)
    if absolute is None:
        return set()
    if _plain_import(edge):
        return _package_members(absolute.split(".")[0], module_paths)
    return _ancestors(absolute) | _from_names(edge.fromlist, absolute, module_paths)


def _plain_import(edge: ImportEdge) -> bool:
    return edge.via == "import" and not edge.level and not edge.fromlist


def _ancestors(absolute: str) -> set[str]:
    parts = absolute.split(".")
    return {".".join(parts[:depth]) for depth in range(1, len(parts) + 1)}


def _from_names(fromlist: tuple[str, ...], absolute: str, module_paths: Mapping[str, str]) -> set[str]:
    names = {f"{absolute}.{item}" for item in fromlist if item != "*"}
    if "*" in fromlist:
        names |= _submodules(absolute, module_paths)
    return names


def _package_members(package: str, module_paths: Mapping[str, str]) -> set[str]:
    return {name for name in module_paths if name == package or name.startswith(package + ".")}


def _submodules(package: str, module_paths: Mapping[str, str]) -> set[str]:
    return {name for name in module_paths if name.startswith(package + ".")}


def _absolute(edge: ImportEdge) -> str | None:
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


def _reals(paths: Iterable[str]) -> set[str]:
    return {_real(path) for path in paths}
