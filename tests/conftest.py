"""Fail any test that does not carry exactly one own @pytest.mark.unit or @pytest.mark.system decorator."""

import logging
import multiprocessing.process
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

from acceptance.steps.nested_pytest_helpers import ADDOPTS, AUTOLOAD_SWITCH, nested_pytest_env

from ._digest_project import digest_project  # noqa: F401

_CATEGORY_MARKERS = ("unit", "system")
_SYSTEM_THRESHOLD_SECONDS = 0.5


def _set_nested_env(patch: pytest.MonkeyPatch) -> None:
    env = nested_pytest_env(os.environ)
    patch.setenv(AUTOLOAD_SWITCH, env[AUTOLOAD_SWITCH])
    patch.setenv(ADDOPTS, env[ADDOPTS])


@pytest.fixture(autouse=True)
def _nested_pytest_loads_only_named_plugins(request, monkeypatch):
    if request.node.get_closest_marker("system") is None:
        return
    _set_nested_env(monkeypatch)


@pytest.fixture(autouse=True)
def _unit_tests_see_no_git_index(request, monkeypatch):
    """A unit test sees no git listing, so the fingerprint starts no git process; a system test runs real git."""
    if request.node.get_closest_marker("system") is None:
        monkeypatch.setattr("mutate4py._tests_fingerprint.tracked_files", lambda _rootdir: None)
        monkeypatch.setattr("mutate4py._digest_inputs.tracked_files", lambda _rootdir: None)


@pytest.fixture(scope="module")
def nested_pytest_env_for_module():
    with pytest.MonkeyPatch.context() as mp:
        _set_nested_env(mp)
        yield


@pytest.fixture(autouse=True)
def _package_logger_level_survives_the_test():
    package_logger = logging.getLogger("mutate4py")
    level = package_logger.level
    yield
    package_logger.setLevel(level)


@pytest.fixture
def nested_pytest_loads_tach(monkeypatch):
    """Name the fork-unsafe tach plugin for a test whose nested pytest must register it."""
    existing = os.environ.get("PYTEST_ADDOPTS", "")
    monkeypatch.setenv("PYTEST_ADDOPTS", f"{existing} -p tach.pytest_plugin".strip())


_SAMPLE_PROJECTS_DIR = Path(__file__).parent / "fixtures"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    if call.when != "call":
        return
    report = outcome.get_result()
    if report.outcome == "failed":
        return
    try:
        item.path.relative_to(_SAMPLE_PROJECTS_DIR)
        return
    except ValueError:
        pass
    categories = [m.name for m in item.own_markers if m.name in _CATEGORY_MARKERS]
    if len(categories) == 1:
        return
    suggested = "system" if call.duration >= _SYSTEM_THRESHOLD_SECONDS else "unit"
    report.outcome = "failed"
    report.longrepr = (
        f"{item.nodeid} has {len(categories)} of @pytest.mark.{{unit,system}}, and it needs exactly one "
        "(mandatory -- see pyproject.toml markers).\n"
        f"Measured duration: {call.duration:.3f}s -> suggested: @pytest.mark.{suggested}\n"
        "(system is a manual call, not duration-based: only for a test that runs real processes "
        "(a fork server, worker servers, nested pytest, a spawned interpreter), outside code mutation and coverage)"
    )


_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PROCESS_ENTRY_POINTS = (
    (subprocess, "Popen", "subprocess.Popen (run, call, check_output)"),
    (os, "fork", "os.fork"),
    (os, "posix_spawn", "os.posix_spawn"),
    (os, "posix_spawnp", "os.posix_spawnp"),
    (multiprocessing.process.BaseProcess, "start", "multiprocessing process start"),
)


def _process_entry_points():
    return [(owner, attr, label) for owner, attr, label in _PROCESS_ENTRY_POINTS if hasattr(owner, attr)]


def _call_site(frame) -> str:
    """The innermost frame, walking out from `frame`, that is this repo's code; falls back to `frame` itself."""
    start = frame
    while frame is not None:
        filename = frame.f_code.co_filename
        if (
            filename != __file__
            and filename.startswith(_REPO_ROOT + os.sep)
            and f"{os.sep}.venv{os.sep}" not in filename
        ):
            return f"{os.path.relpath(filename, _REPO_ROOT)}:{frame.f_lineno} in {frame.f_code.co_name}"
        frame = frame.f_back
    return f"{start.f_code.co_filename}:{start.f_lineno}"


def _refusal(nodeid: str, label: str, refusals: list[str], original):
    def refuse(*_args, **_kwargs):
        site = _call_site(sys._getframe(1))
        message = (
            f"unit test {nodeid} creates a process ({label}) at {site}; mark it `system` or call the code in-process"
        )
        refusals.append(message)
        pytest.fail(message, pytrace=False)

    refuse.guard_original = original
    return refuse


@contextmanager
def _no_process_creation(nodeid: str):
    """Make every process entry point refuse until the block exits, yielding the refusal list."""
    refusals: list[str] = []
    entry_points = _process_entry_points()
    saved = [(owner, attr, getattr(owner, attr)) for owner, attr, _label in entry_points]
    for (owner, attr, label), (_owner, _attr, original) in zip(entry_points, saved, strict=True):
        setattr(owner, attr, _refusal(nodeid, label, refusals, original))
    try:
        yield refusals
    finally:
        for owner, attr, original in reversed(saved):
            setattr(owner, attr, original)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    if item.get_closest_marker("unit") is None:
        return (yield)
    with _no_process_creation(item.nodeid) as refusals:
        result = yield
    if refusals:
        pytest.fail(refusals[0], pytrace=False)
    return result


def _restore_leaked_refusals():
    """Put the original back on every entry point that still holds a refusal (however deeply nested)."""
    for owner, attr, _label in _process_entry_points():
        current = getattr(owner, attr)
        original = current
        while hasattr(original, "guard_original"):
            original = original.guard_original
        if original is not current:
            setattr(owner, attr, original)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item, nextitem):
    """Put back the original entry points that a test's monkeypatch left holding a refusal."""
    try:
        return (yield)
    finally:
        _restore_leaked_refusals()
