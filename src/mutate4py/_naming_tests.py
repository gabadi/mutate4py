"""The Naming tests of a source module: the collected test files that reach it through imports of the project."""

import ast
import os
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping

from mutate4py._measure_record import MeasureRecord, in_project

__all__ = ["naming_tests"]

_DYNAMIC_IMPORTS = frozenset({"import_module", "__import__"})
_DYNAMIC_MARKERS = tuple(name.encode() for name in sorted(_DYNAMIC_IMPORTS))
_BLOCKS = (ast.stmt, ast.ExceptHandler, ast.match_case)


def naming_tests(record: MeasureRecord, sources: Iterable[str]) -> dict[str, frozenset[str]]:
    """For each source path, the collected test files (relative to rootdir) whose imports reach it, step by step."""
    importers = _importers(record)
    tests = set(record.test_files)
    return {
        source: frozenset(os.path.relpath(path, record.rootdir) for path in _reaching(source, importers) & tests)
        for source in sources
    }


def _reaching(source: str, importers: Mapping[str, set[str]]) -> set[str]:
    """The source and every module that imports it, directly or through other modules."""
    seen = {source}
    pending = [source]
    while pending:
        for importer in importers.get(pending.pop(), ()):
            if importer not in seen:
                seen.add(importer)
                pending.append(importer)
    return seen


def _importers(record: MeasureRecord) -> dict[str, set[str]]:
    """For each project module, the project modules and test files whose import statements name it."""
    names = _names_by_path(record)
    by_name = {name: path for path, found in names.items() for name in found}
    importers: dict[str, set[str]] = defaultdict(set)
    for path in names.keys() | set(record.test_files):
        for imported in _linked(_imported_by(path, names.get(path, ())), by_name):
            importers[imported].add(path)
    return importers


def _names_by_path(record: MeasureRecord) -> dict[str, set[str]]:
    """The names each project module was loaded under; a module outside the project is left out."""
    names: dict[str, set[str]] = defaultdict(set)
    for name, path in record.module_paths.items():
        if path.endswith(".py") and in_project(path, record.rootdir):
            names[path].add(name)
    return names


def _linked(imported: Iterable[str], by_name: Mapping[str, str]) -> set[str]:
    """The paths of the project modules that importing each name loads: the module and each package above it."""
    return {by_name[prefix] for name in imported for prefix in _prefixes(name) if prefix in by_name}


def _prefixes(name: str) -> list[str]:
    parts = name.split(".")
    return [".".join(parts[:end]) for end in range(1, len(parts) + 1)]


def _imported_by(path: str, names: Iterable[str]) -> set[str]:
    """Every module name the file imports, a relative import read from the package of each name the file has."""
    nodes = _import_nodes(path)
    packages = {_package_of(name, path) for name in names} or {None}
    return {name for package in packages for node in nodes for name in _names_of(node, package)}


def _package_of(name: str, path: str) -> str | None:
    if os.path.basename(path) == "__init__.py":
        return name
    return name.rpartition(".")[0] or None


def _import_nodes(path: str) -> list[ast.AST]:
    """The import statements of the file, and its calls if it names a dynamic import; none if it is unreadable."""
    try:
        with open(path, "rb") as handle:
            source = handle.read()
        tree = ast.parse(source)
    except (OSError, SyntaxError, ValueError):
        return []
    found: list[ast.AST] = [node for node in _blocks(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
    return found + _calls(tree, source)


def _blocks(tree: ast.Module) -> Iterator[ast.AST]:
    """Every statement of the tree, nested ones too; the walk does not enter an expression."""
    pending: list[ast.AST] = [tree]
    while pending:
        for child in ast.iter_child_nodes(pending.pop()):
            if isinstance(child, _BLOCKS):
                pending.append(child)
                yield child


def _calls(tree: ast.Module, source: bytes) -> list[ast.AST]:
    """Every call in the tree, when the source holds the name of a dynamic import; else none, which is cheaper."""
    if not any(marker in source for marker in _DYNAMIC_MARKERS):
        return []
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call)]


def _names_of(node: ast.AST, package: str | None) -> set[str]:
    if isinstance(node, ast.Import):
        return {alias.name for alias in node.names}
    if isinstance(node, ast.ImportFrom):
        return _from_names(node, package)
    return _called_names(node) if isinstance(node, ast.Call) else set()


def _from_names(node: ast.ImportFrom, package: str | None) -> set[str]:
    base = _absolute(node.module, node.level, package)
    if base is None:
        return set()
    return {base, *(f"{base}.{alias.name}" for alias in node.names)}


def _called_names(node: ast.Call) -> set[str]:
    """The module a call of `import_module` or `__import__` names with a string literal; a computed name is lost."""
    function = node.func
    called = function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", None)
    first = node.args[0] if node.args else None
    if called in _DYNAMIC_IMPORTS and isinstance(first, ast.Constant) and isinstance(first.value, str):
        return {first.value}
    return set()


def _absolute(module: str | None, level: int, package: str | None) -> str | None:
    """The dotted name a `from` import names; None when its dots climb above the top package."""
    if not level:
        return module
    parents = package.split(".") if package else []
    if level > len(parents):
        return None
    anchor = parents[: len(parents) - level + 1]
    return ".".join([*anchor, *([module] if module else [])])
