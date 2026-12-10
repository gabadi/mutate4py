"""The record one Measurement session writes, and the pure logic that builds and reads it."""

import json
import os
import sys
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from typing import Literal

__all__ = [
    "FixtureSetup",
    "ImportEdge",
    "MeasureRecord",
    "SessionFacts",
    "SessionLog",
    "Timing",
    "core_from_sys_info",
    "dump_record",
    "load_record",
    "collection_context",
    "file_of_test",
    "module_paths_of",
    "shared_fixture_context",
    "test_roots",
    "EMPTY_CONTEXT",
    "SHARED_SCOPES",
]

_TRACER_CORES = {"CTracer": "ctrace", "PyTracer": "pytrace", "SysMonitor": "sysmon"}
_CONFTEST = "conftest.py"
EMPTY_CONTEXT = ""
SHARED_SCOPES = frozenset({"session", "package"})
_FIXTURE_CONTEXT = "fixture:"
_COLLECTION_CONTEXT = "collection:"


def core_from_sys_info(sys_info: Iterable[tuple[str, object]]) -> str:
    """The core coverage.py is running, from `Coverage.sys_info()`; an unknown tracer name is passed through."""
    tracer = str(dict(sys_info).get("core"))
    return _TRACER_CORES.get(tracer, tracer)


def file_of_test(nodeid: str) -> str:
    """The test file part of a node id, relative to rootdir like the id itself."""
    return nodeid.split("::", 1)[0]


def shared_fixture_context(fixture: str) -> str:
    """The read context of a shared-scope fixture's setup; its reads reach every test that requests it."""
    return _FIXTURE_CONTEXT + fixture


def collection_context(test_file: str) -> str:
    """The read context of a test module's collection: its import-time reads belong to the module's tests."""
    return _COLLECTION_CONTEXT + test_file


def module_paths_of(modules: Mapping[str, object]) -> dict[str, str]:
    paths = {}
    for name, module in list(modules.items()):
        path = getattr(module, "__file__", None)
        if isinstance(path, str):
            paths[name] = path
    return paths


@dataclass(frozen=True)
class Timing:
    """One test's measured time: the whole protocol, and its setup phase alone."""

    duration: float
    setup: float


@dataclass(frozen=True)
class FixtureSetup:
    """One fixture setup pytest ran, charged to the node id of the test running at the time."""

    fixture: str
    scope: str
    duration: float
    nodeid: str


@dataclass(frozen=True)
class ImportEdge:
    importer: str | None
    package: str | None
    name: str
    level: int
    fromlist: tuple[str, ...]
    via: Literal["import", "import_module"]


@dataclass(frozen=True)
class SessionFacts:
    """What the plugin reads off the finished session, as plain values."""

    core: str
    collected: int
    args: tuple[str, ...]
    rootdir: str
    inipath: str | None
    plugin_files: tuple[str, ...]
    module_files: tuple[str, ...]
    test_files: tuple[str, ...]
    deselected_files: tuple[str, ...] = ()
    imports: tuple[ImportEdge, ...] = ()
    module_paths: dict[str, str] = field(default_factory=dict)
    reads: dict[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class MeasureRecord:
    core: str
    collected: int
    args: tuple[str, ...]
    rootdir: str
    inipath: str | None
    tests: dict[str, Timing]
    requested: dict[str, tuple[str, ...]]
    fixture_setups: tuple[FixtureSetup, ...]
    failed: tuple[str, ...]
    test_files: tuple[str, ...]
    conftests: tuple[str, ...]
    support_modules: tuple[str, ...]
    imports: tuple[ImportEdge, ...] = ()
    module_paths: dict[str, str] = field(default_factory=dict)
    session_roots: tuple[str, ...] = ()
    reads: dict[str, tuple[str, ...]] = field(default_factory=dict)


def test_roots(test_files: Iterable[str], rootdir: str) -> set[str]:
    """The directory of each test file and its ancestors, stopping below rootdir."""
    roots = set()
    for test_file in test_files:
        directory = os.path.dirname(test_file)
        while directory.startswith(rootdir + os.sep):
            roots.add(directory)
            directory = os.path.dirname(directory)
    return roots


def _support_modules(facts: SessionFacts, conftests: tuple[str, ...]) -> tuple[str, ...]:
    roots = test_roots(facts.test_files, facts.rootdir)
    excluded = set(facts.test_files) | set(facts.deselected_files) | set(conftests)
    return tuple(
        sorted(
            path for path in set(facts.module_files) - excluded if any(path.startswith(root + os.sep) for root in roots)
        )
    )


@dataclass
class SessionLog:
    """Accumulates the session's events; `finish` turns them into a record."""

    _phases: dict[str, dict[str, float]] = field(default_factory=dict)
    _requested: dict[str, tuple[str, ...]] = field(default_factory=dict)
    _fixture_setups: list[FixtureSetup] = field(default_factory=list)
    _failed: list[str] = field(default_factory=list)
    _current: str = ""

    def test_started(self, nodeid: str, fixturenames: Iterable[str]) -> None:
        self._current = nodeid
        self._phases.setdefault(nodeid, {})
        self._requested[nodeid] = tuple(fixturenames)

    def test_phase(self, nodeid: str, when: str, duration: float, *, failed: bool) -> None:
        self._phases.setdefault(nodeid, {})[when] = duration
        if failed:
            self._fail(nodeid)

    def collection_failed(self, nodeid: str) -> None:
        self._fail(nodeid)

    def fixture_set_up(self, fixture: str, scope: str, duration: float) -> None:
        self._fixture_setups.append(FixtureSetup(fixture, scope, duration, self._current))

    def _fail(self, nodeid: str) -> None:
        if nodeid not in self._failed:
            self._failed.append(nodeid)

    def finish(self, facts: SessionFacts, tracked: frozenset[str] | None = None) -> MeasureRecord:
        """The record of the session; `tracked` is the git index under rootdir, or None to keep every read under it."""
        tests = {
            nodeid: Timing(duration=sum(phases.values()), setup=phases.get("setup", 0.0))
            for nodeid, phases in self._phases.items()
        }
        conftests = _resolve_all(path for path in facts.plugin_files if os.path.basename(path) == _CONFTEST)
        session_roots = _resolve_all(path for path in facts.plugin_files if os.path.basename(path) != _CONFTEST)
        resolved = _resolved(facts, tracked)
        return MeasureRecord(
            core=resolved.core,
            collected=resolved.collected,
            args=resolved.args,
            rootdir=resolved.rootdir,
            inipath=resolved.inipath,
            tests=tests,
            requested=dict(self._requested),
            fixture_setups=tuple(self._fixture_setups),
            failed=tuple(self._failed),
            test_files=resolved.test_files,
            conftests=conftests,
            support_modules=_support_modules(resolved, conftests),
            imports=resolved.imports,
            module_paths=resolved.module_paths,
            session_roots=session_roots,
            reads=resolved.reads,
        )


def _resolve(path: str) -> str:
    return os.path.realpath(path)


def _resolve_all(paths: Iterable[str]) -> tuple[str, ...]:
    return tuple(_resolve(path) for path in paths)


def _resolved(facts: SessionFacts, tracked: frozenset[str] | None) -> SessionFacts:
    rootdir = _resolve(facts.rootdir)
    return replace(
        facts,
        rootdir=rootdir,
        inipath=_resolve(facts.inipath) if facts.inipath is not None else None,
        module_files=_resolve_all(facts.module_files),
        test_files=tuple(sorted(set(_resolve_all(facts.test_files)))),
        deselected_files=tuple(sorted(set(_resolve_all(facts.deselected_files)))),
        imports=tuple(
            replace(edge, importer=_resolve(edge.importer)) if edge.importer is not None else edge
            for edge in facts.imports
        ),
        module_paths={name: _resolve(path) for name, path in facts.module_paths.items()},
        reads=_reads_under(facts.reads, rootdir, tracked),
    )


_ENVIRONMENT_PARTS = frozenset({".venv", "site-packages"})


def _is_kept(path: str, rootdir: str, tracked: frozenset[str] | None) -> bool:
    """Whether a read lies under rootdir: git-tracked when the tracked set is known, else not in an environment."""
    if not path.startswith(rootdir + os.sep):
        return False
    if tracked is not None:
        return os.path.relpath(path, rootdir) in tracked
    return not _in_environment(path)


def _in_environment(path: str) -> bool:
    """Whether a resolved path lies in the running interpreter's prefix or in a conventional environment directory."""
    return path.startswith(_resolve(sys.prefix) + os.sep) or not _ENVIRONMENT_PARTS.isdisjoint(path.split(os.sep))


def _reads_under(
    reads: Mapping[str, Iterable[str]], rootdir: str, tracked: frozenset[str] | None
) -> dict[str, tuple[str, ...]]:
    """Each context's reads resolved through symlinks, kept under rootdir and, when known, git-tracked; deduplicated."""
    kept = {}
    for context, paths in reads.items():
        resolved = dict.fromkeys(path for path in map(_resolve, paths) if _is_kept(path, rootdir, tracked))
        if resolved:
            kept[context] = tuple(resolved)
    return kept


def dump_record(record: MeasureRecord) -> str:
    return json.dumps(asdict(record))


def load_record(text: str) -> MeasureRecord:
    raw = json.loads(text)
    return MeasureRecord(
        core=raw["core"],
        collected=raw["collected"],
        args=tuple(raw["args"]),
        rootdir=raw["rootdir"],
        inipath=raw["inipath"],
        tests={nodeid: Timing(**timing) for nodeid, timing in raw["tests"].items()},
        requested={nodeid: tuple(names) for nodeid, names in raw["requested"].items()},
        fixture_setups=tuple(FixtureSetup(**setup) for setup in raw["fixture_setups"]),
        failed=tuple(raw["failed"]),
        test_files=tuple(raw["test_files"]),
        conftests=tuple(raw["conftests"]),
        support_modules=tuple(raw["support_modules"]),
        imports=tuple(_import_edge(edge) for edge in raw["imports"]),
        module_paths=dict(raw["module_paths"]),
        session_roots=tuple(raw["session_roots"]),
        reads={context: tuple(paths) for context, paths in raw["reads"].items()},
    )


def _import_edge(raw: dict) -> ImportEdge:
    return ImportEdge(**{**raw, "fromlist": tuple(raw["fromlist"])})
