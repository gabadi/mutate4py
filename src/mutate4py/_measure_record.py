"""The record one Measurement session writes, and the pure logic that builds and reads it."""

import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from typing import Literal

from mutate4py._py_tree import walkable_dirs
from mutate4py._sysmon_session import EMPTY_CONTEXT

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
    "file_of_test",
    "in_project",
    "module_paths_of",
    "EMPTY_CONTEXT",
    "SHARED_SCOPES",
]

_TRACER_CORES = {"CTracer": "ctrace", "PyTracer": "pytrace", "SysMonitor": "sysmon"}
_CONFTEST = "conftest.py"
_SITE_PACKAGES = "site-packages"
SHARED_SCOPES = frozenset({"session", "package"})


def core_from_sys_info(sys_info: Iterable[tuple[str, object]]) -> str:
    """The core coverage.py is running, from `Coverage.sys_info()`; an unknown tracer name is passed through."""
    tracer = str(dict(sys_info).get("core"))
    return _TRACER_CORES.get(tracer, tracer)


def file_of_test(nodeid: str) -> str:
    """The test file part of a node id, relative to rootdir like the id itself."""
    return nodeid.split("::", 1)[0]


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
    plugin_files: tuple[str, ...]
    test_files: tuple[str, ...]
    imports: tuple[ImportEdge, ...] = ()
    module_paths: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class MeasureRecord:
    core: str
    collected: int
    args: tuple[str, ...]
    rootdir: str
    tests: dict[str, Timing]
    requested: dict[str, tuple[str, ...]]
    fixture_setups: tuple[FixtureSetup, ...]
    failed: tuple[str, ...]
    test_files: tuple[str, ...]
    conftests: tuple[str, ...]
    imports: tuple[ImportEdge, ...] = ()
    module_paths: dict[str, str] = field(default_factory=dict)
    session_roots: tuple[str, ...] = ()
    test_code_files: dict[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass
class SessionLog:
    """Accumulates the session's events; `finish` turns them into a record."""

    _phases: dict[str, dict[str, float]] = field(default_factory=dict)
    _requested: dict[str, tuple[str, ...]] = field(default_factory=dict)
    _fixture_setups: list[FixtureSetup] = field(default_factory=list)
    _failed: list[str] = field(default_factory=list)
    _code_files: dict[str, tuple[str, ...]] = field(default_factory=dict)
    _current: str = ""

    def test_started(self, nodeid: str, fixturenames: Iterable[str], code_files: Iterable[str] = ()) -> None:
        self._current = nodeid
        self._phases.setdefault(nodeid, {})
        self._requested[nodeid] = tuple(fixturenames)
        self._code_files[nodeid] = tuple(code_files)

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

    def finish(self, facts: SessionFacts) -> MeasureRecord:
        tests = {
            nodeid: Timing(duration=sum(phases.values()), setup=phases.get("setup", 0.0))
            for nodeid, phases in self._phases.items()
        }
        conftests = _resolve_all(path for path in facts.plugin_files if os.path.basename(path) == _CONFTEST)
        session_roots = _resolve_all(path for path in facts.plugin_files if os.path.basename(path) != _CONFTEST)
        resolved = _resolved(facts)
        return MeasureRecord(
            core=resolved.core,
            collected=resolved.collected,
            args=resolved.args,
            rootdir=resolved.rootdir,
            tests=tests,
            requested=dict(self._requested),
            fixture_setups=tuple(self._fixture_setups),
            failed=tuple(self._failed),
            test_files=resolved.test_files,
            conftests=conftests,
            imports=resolved.imports,
            module_paths=resolved.module_paths,
            session_roots=session_roots,
            test_code_files=_project_files(self._code_files, resolved.rootdir),
        )


def _resolve(path: str) -> str:
    return os.path.realpath(path)


def _resolve_all(paths: Iterable[str]) -> tuple[str, ...]:
    return tuple(_resolve(path) for path in paths)


def in_project(path: str, rootdir: str) -> bool:
    """Whether a resolved path is inside rootdir and under no dot, venv, node_modules or site-packages folder."""
    folders = os.path.relpath(path, rootdir).split(os.sep)[:-1]
    return len(walkable_dirs(folders)) == len(folders) and _SITE_PACKAGES not in folders


def _project_paths(files: tuple[str, ...], real: Mapping[str, str], rootdir: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(real[path] for path in files if in_project(real[path], rootdir)))


def _project_files(files_by_test: Mapping[str, tuple[str, ...]], rootdir: str) -> dict[str, tuple[str, ...]]:
    """Each test's code files, resolved and kept when they are the project's own; a test with none is left out."""
    real = {path: _resolve(path) for files in files_by_test.values() for path in files}
    kept = {nodeid: _project_paths(files, real, rootdir) for nodeid, files in files_by_test.items()}
    return {nodeid: files for nodeid, files in kept.items() if files}


def _resolved(facts: SessionFacts) -> SessionFacts:
    return replace(
        facts,
        rootdir=_resolve(facts.rootdir),
        test_files=tuple(sorted(set(_resolve_all(facts.test_files)))),
        imports=tuple(
            replace(edge, importer=_resolve(edge.importer)) if edge.importer is not None else edge
            for edge in facts.imports
        ),
        module_paths={name: _resolve(path) for name, path in facts.module_paths.items()},
    )


def dump_record(record: MeasureRecord) -> str:
    return json.dumps(asdict(record))


def load_record(text: str) -> MeasureRecord:
    raw = json.loads(text)
    return MeasureRecord(
        core=raw["core"],
        collected=raw["collected"],
        args=tuple(raw["args"]),
        rootdir=raw["rootdir"],
        tests={nodeid: Timing(**timing) for nodeid, timing in raw["tests"].items()},
        requested={nodeid: tuple(names) for nodeid, names in raw["requested"].items()},
        fixture_setups=tuple(FixtureSetup(**setup) for setup in raw["fixture_setups"]),
        failed=tuple(raw["failed"]),
        test_files=tuple(raw["test_files"]),
        conftests=tuple(raw["conftests"]),
        imports=tuple(_import_edge(edge) for edge in raw["imports"]),
        module_paths=dict(raw["module_paths"]),
        session_roots=tuple(raw["session_roots"]),
        test_code_files={nodeid: tuple(files) for nodeid, files in raw["test_code_files"].items()},
    )


def _import_edge(raw: dict) -> ImportEdge:
    return ImportEdge(**{**raw, "fromlist": tuple(raw["fromlist"])})
