"""The Naming tests of a source module: the collected test files whose import statements name it."""

import ast
import os
from collections import defaultdict
from collections.abc import Iterable

from mutate4py._measure_record import MeasureRecord

__all__ = ["naming_tests"]


def naming_tests(record: MeasureRecord, sources: Iterable[str]) -> dict[str, frozenset[str]]:
    """For each source path, the collected test files (relative to rootdir) that import a name it is loaded under."""
    names = defaultdict(set)
    for name, path in record.module_paths.items():
        names[path].add(name)
    imported = {test: _imported_by(test, names[test]) for test in record.test_files}
    return {
        source: frozenset(
            os.path.relpath(test, record.rootdir) for test, found in imported.items() if found & names[source]
        )
        for source in sources
    }


def _imported_by(test: str, test_names: Iterable[str]) -> set[str]:
    """Every module name the test file imports, a relative import read from the package of each name the test has."""
    tree = _parsed(test)
    packages = {name.rpartition(".")[0] for name in test_names} or {None}
    return {name for package in packages for name in _imported_names(tree, package)}


def _parsed(path: str) -> ast.Module:
    try:
        with open(path, "rb") as handle:
            return ast.parse(handle.read())
    except (OSError, SyntaxError, ValueError):
        return ast.parse("")


def _imported_names(tree: ast.Module, package: str | None) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names |= _from_names(node, package)
    return names


def _from_names(node: ast.ImportFrom, package: str | None) -> set[str]:
    base = _absolute(node.module, node.level, package)
    if base is None:
        return set()
    return {base, *(f"{base}.{alias.name}" for alias in node.names)}


def _absolute(module: str | None, level: int, package: str | None) -> str | None:
    """The dotted name a `from` import names; None when its dots climb above the top package."""
    if not level:
        return module
    parents = package.split(".") if package else []
    if level > len(parents):
        return None
    anchor = parents[: len(parents) - level + 1]
    return ".".join([*anchor, *([module] if module else [])])
