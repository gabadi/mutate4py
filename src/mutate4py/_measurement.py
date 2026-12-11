"""The Measurement: one pytest session under one coverage.py core, with one context per test."""

import contextlib
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field, replace
from types import MappingProxyType

from coverage import CoverageData

from mutate4py._importing_tests import ALL, AllTests, importing_tests
from mutate4py._measure_record import (
    EMPTY_CONTEXT,
    SHARED_SCOPES,
    FixtureSetup,
    ImportEdge,
    MeasureRecord,
    file_of_test,
    load_record,
)
from mutate4py._plugin_neutralisation import neutralising_args
from mutate4py._selection_outcome import Narrowed, Static, Uncovered
from mutate4py._sysmon_session import NO_FREE_TOOL_ID_EXIT, measurement_core
from mutate4py._tests_digest import DigestInputs

__all__ = [
    "ALL",
    "CoverageCoreRefused",
    "MeasureRequest",
    "Measurement",
    "MeasurementFailed",
    "Narrowed",
    "Static",
    "Uncovered",
    "check_core",
    "measure",
    "measure_in_scratch",
    "measurement_from",
    "raise_for_session",
]

_BOOTSTRAP = """
import json, sys
config = json.load(open(sys.argv[1]))
import coverage
cov = coverage.Coverage(config_file=False, data_file=config["data_file"], include=config["include"], branch=False)
cov.set_option("run:disable_warnings", ["no-data-collected"])
try:
    cov.set_option("run:core", config["core"])
except Exception:
    pass
cov.start()
try:
    from mutate4py._sysmon_session import NO_FREE_TOOL_ID_EXIT, NoFreeToolId, session_for
    try:
        sysmon = session_for(config["core"], config["include"])
    except NoFreeToolId:
        sys.exit(NO_FREE_TOOL_ID_EXIT)
    from mutate4py._import_recorder import ImportRecorder
    imports = ImportRecorder()
    imports.install()
    import pytest
    from mutate4py._measure_plugin import MeasurePlugin
    status = pytest.main(sys.argv[2:], plugins=[MeasurePlugin(cov, config["record_file"], imports, sysmon)])
finally:
    cov.stop()
    cov.save()
sys.exit(int(status))
"""
_NO_TESTS_EXIT = 5
_DROPPED_ENV = ("COVERAGE_PROCESS_START", "COVERAGE_RCFILE")
_DROPPED_ENV_PREFIX = "COV_CORE_"

_PYTRACE_NOTE = (
    "coverage.py's C tracer is unavailable, so the Measurement ran under the pytrace core: correct, but slower."
)
_NO_TOOL_ID_NOTE = (
    "note: no sys.monitoring tool id is free in the Project environment; "
    "the Measurement runs under the ctrace core instead of the sysmon core."
)
_CORE_HINT = (
    "mutate4py sets COVERAGE_CORE itself and ignores coverage's config file; "
    "check that nothing in the Project environment overrides COVERAGE_CORE or restarts coverage, "
    "and that coverage>=7.10 with its C extension is installed there."
)

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MeasureRequest:
    cwd: str
    pytest_args: tuple[str, ...]
    target_files: tuple[str, ...]
    scratch_dir: str
    core: str = field(default_factory=lambda: measurement_core(sys.version_info))

    def __post_init__(self) -> None:
        if not self.target_files:
            raise ValueError("the Measurement needs at least one target file")


class MeasurementFailed(Exception):
    """The Measurement session did not pass, so there is no Baseline."""

    def __init__(self, *, failing_node_ids: tuple[str, ...] = (), no_tests: bool = False, reason: str = "") -> None:
        if no_tests:
            message = "the Measurement collected no tests"
        elif failing_node_ids:
            message = "baseline failed: " + ", ".join(failing_node_ids)
        else:
            message = f"baseline failed: {reason}"
        super().__init__(message)
        self.failing_node_ids = failing_node_ids
        self.no_tests = no_tests
        self.reason = reason


class CoverageCoreRefused(Exception):
    """The session ran under another coverage.py core than the Measurement asked for."""

    def __init__(self, asked: str, ran: str) -> None:
        super().__init__(
            f"the Measurement asked for coverage.py's {asked} core and it ran under its {ran} core, "
            f"so its per-test contexts cannot be trusted. {_CORE_HINT}"
        )
        self.asked = asked
        self.ran = ran


def check_core(asked: str, ran: str) -> None:
    """Refuse a session whose core is not the one asked for; pytrace stands in for a ctrace that has no C tracer."""
    if ran != asked and (asked, ran) != ("ctrace", "pytrace"):
        raise CoverageCoreRefused(asked, ran)


def _canonical(path: str) -> str:
    return os.path.realpath(path)


@dataclass(frozen=True)
class Measurement:
    """One passing Measurement session: its Baseline, Coverage gate input and Test map, all from one data read."""

    _contexts: MappingProxyType[str, MappingProxyType[int, frozenset[str]]]
    _durations: MappingProxyType[str, float]
    _largest_setup: MappingProxyType[str, float]
    _importing: MappingProxyType[str, frozenset[str] | AllTests]
    _record: MeasureRecord
    wall: float
    _memo: dict[str, DigestInputs] = field(default_factory=dict, init=False, compare=False, repr=False)

    @property
    def core(self) -> str:
        return self._record.core

    @property
    def note(self) -> str | None:
        return _PYTRACE_NOTE if self.core == "pytrace" else None

    @property
    def tests(self) -> int:
        return self._record.collected

    @property
    def rootdir(self) -> str:
        return self._record.rootdir

    @property
    def test_code_files(self) -> tuple[str, ...]:
        """The project files that hold the code of the tests of this session, resolved and without repeats."""
        return tuple(sorted({path for paths in self._record.test_code_files.values() for path in paths}))

    @property
    def imports(self) -> tuple[ImportEdge, ...]:
        return self._record.imports

    @property
    def positional_args(self) -> tuple[str, ...]:
        """pytest's parsed positional arguments, which a narrowed run replaces."""
        return self._record.args

    @property
    def per_mutant_overhead(self) -> float:
        return max(0.0, self.wall - sum(self._durations.values()))

    def budget_of(self, node_ids: "frozenset[str] | AllTests") -> float:
        """The tests' summed durations plus the largest fixture setup seen in their files."""
        ids = self._durations.keys() if node_ids is ALL else node_ids
        longest = max(self._durations.values(), default=0.0)
        total = sum(self._durations.get(node_id, longest) for node_id in ids)
        setup = max((self._largest_setup.get(file_of_test(node_id), 0.0) for node_id in ids), default=0.0)
        return total + setup

    def _line_contexts(self, path: str) -> MappingProxyType:
        return self._contexts.get(_canonical(path), MappingProxyType({}))

    def outcome(self, path: str, line: int) -> Narrowed | Static | Uncovered:
        contexts = self._line_contexts(path).get(line, frozenset())
        named = contexts - {EMPTY_CONTEXT}
        if named:
            return Narrowed(named)
        return Static(self._importing.get(_canonical(path), ALL)) if contexts else Uncovered()

    def node_ids_in(self, files: frozenset[str]) -> list[str]:
        return sorted(node_id for node_id in self._durations if file_of_test(node_id) in files)

    def covered_lines(self, path: str) -> frozenset[int]:
        return frozenset(self._line_contexts(path))

    def empty_lines(self, path: str) -> frozenset[int]:
        return frozenset(line for line, contexts in self._line_contexts(path).items() if EMPTY_CONTEXT in contexts)

    def digest_inputs(self) -> DigestInputs:
        """The tests digest's inputs, built once: each measured line's reaching test files, and the session's files."""
        if "inputs" not in self._memo:
            self._memo["inputs"] = self._build_digest_inputs()
        return self._memo["inputs"]

    def _build_digest_inputs(self) -> DigestInputs:
        return DigestInputs.from_record(self._record, self._contexts, self._importing)


def _largest_setup_by_file(record: MeasureRecord) -> dict[str, float]:
    """Per test file, the largest fixture setup its tests can pay: their own, or a shared-scope one they request."""
    requested_by_file: dict[str, set[str]] = {}
    for node_id, names in record.requested.items():
        requested_by_file.setdefault(file_of_test(node_id), set()).update(names)
    return {
        test_file: max(
            (setup.duration for setup in record.fixture_setups if _payable(setup, test_file, requested)),
            default=0.0,
        )
        for test_file, requested in requested_by_file.items()
    }


def _payable(setup: FixtureSetup, test_file: str, requested: set[str]) -> bool:
    """Whether a test in `test_file` can pay for this setup."""
    return file_of_test(setup.nodeid) == test_file or (setup.scope in SHARED_SCOPES and setup.fixture in requested)


def measurement_from(data: CoverageData, record: MeasureRecord, wall: float) -> Measurement:
    """Index one session's coverage data and record into a Measurement."""
    contexts = {
        _canonical(path): MappingProxyType(
            {line: frozenset(names) for line, names in data.contexts_by_lineno(path).items()}
        )
        for path in data.measured_files()
    }
    return Measurement(
        _contexts=MappingProxyType(contexts),
        _durations=MappingProxyType({node_id: timing.duration for node_id, timing in record.tests.items()}),
        _largest_setup=MappingProxyType(_largest_setup_by_file(record)),
        _importing=MappingProxyType(importing_tests(record, data.measured_files())),
        _record=record,
        wall=wall,
    )


def _session_env(core: str) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in _DROPPED_ENV and not key.startswith(_DROPPED_ENV_PREFIX)
    }
    env["COVERAGE_CORE"] = core
    return env


def _read_record(record_file: str) -> MeasureRecord | None:
    try:
        with open(record_file) as f:
            return load_record(f.read())
    except FileNotFoundError:
        return None


def _failure_reason(returncode: int, output: bytes) -> str:
    """pytest's last error line (it prints usage and import errors there), else its last line."""
    lines = output.decode(errors="replace").splitlines()
    errors = [line for line in lines if "error:" in line.lower()]
    last = _last_nonblank(errors or lines)
    return f"{last} (exit code {returncode})" if last else f"exit code {returncode}"


def _last_nonblank(lines: list[str]) -> str:
    return next((line.strip() for line in reversed(lines) if line.strip()), "")


def raise_for_session(returncode: int, output: bytes, record: MeasureRecord | None) -> None:
    """The Measurement is the Baseline: raise unless the session passed and wrote its record."""
    if returncode == _NO_TESTS_EXIT:
        raise MeasurementFailed(no_tests=True)
    if returncode != 0 or record is None:
        failed = record.failed if record is not None else ()
        raise MeasurementFailed(failing_node_ids=failed, reason=_failure_reason(returncode, output))


def _run_session(request: MeasureRequest, files: dict[str, str]) -> tuple[subprocess.CompletedProcess, float]:
    include = [_canonical(os.path.join(request.cwd, path)) for path in request.target_files]
    with open(files["config_file"], "w") as f:
        json.dump(
            {
                "data_file": files["data_file"],
                "record_file": files["record_file"],
                "include": include,
                "core": request.core,
            },
            f,
        )
    argv = [
        sys.executable,
        "-c",
        _BOOTSTRAP,
        files["config_file"],
        *request.pytest_args,
        *neutralising_args(request.pytest_args, cwd=request.cwd),
    ]
    start = time.monotonic()
    result = subprocess.run(argv, cwd=request.cwd, env=_session_env(request.core), capture_output=True)
    return result, time.monotonic() - start


def _remove(files: dict[str, str]) -> None:
    for path in files.values():
        with contextlib.suppress(FileNotFoundError):
            os.remove(path)


def _run_with_fallback(
    request: MeasureRequest, files: dict[str, str]
) -> tuple[MeasureRequest, subprocess.CompletedProcess, float]:
    """Run the session; if it found no free tool id, say so and run it again under ctrace from clean files."""
    result, wall = _run_session(request, files)
    if result.returncode != NO_FREE_TOOL_ID_EXIT:
        return request, result, wall
    _logger.info(_NO_TOOL_ID_NOTE)
    _remove(files)
    request = replace(request, core="ctrace")
    result, wall = _run_session(request, files)
    return request, result, wall


def measure(request: MeasureRequest) -> Measurement:
    """Run the Measurement session and index what it recorded, removing its scratch files before returning."""
    files = {
        name: os.path.join(request.scratch_dir, f"measurement.{name}")
        for name in ("config_file", "data_file", "record_file")
    }
    try:
        request, result, wall = _run_with_fallback(request, files)
        record = _read_record(files["record_file"])
        raise_for_session(result.returncode, result.stdout + result.stderr, record)
        check_core(request.core, record.core)
        data = CoverageData(basename=files["data_file"])
        data.read()
        try:
            return measurement_from(data, record, wall)
        finally:
            data.close(force=True)
    finally:
        _remove(files)


def measure_in_scratch(
    *,
    cwd: str,
    pytest_args: tuple[str, ...] | list[str],
    target_files: tuple[str, ...],
) -> Measurement:
    """`measure` with its own temporary scratch directory, removed before this returns."""
    with tempfile.TemporaryDirectory(prefix="mutate4py-measurement-") as scratch_dir:
        return measure(
            MeasureRequest(
                cwd=cwd,
                pytest_args=tuple(pytest_args),
                target_files=tuple(target_files),
                scratch_dir=scratch_dir,
            )
        )
