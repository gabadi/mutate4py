"""The pytest plugin inside the Measurement session: it forwards pytest's hooks and writes the record."""

import sys
import time

import pytest

from mutate4py._git_tracked import tracked_files
from mutate4py._measure_record import (
    SHARED_SCOPES,
    SessionFacts,
    SessionLog,
    collection_context,
    core_from_sys_info,
    dump_record,
    module_paths_of,
    shared_fixture_context,
)

__all__ = ["MeasurePlugin"]


class MeasurePlugin:
    def __init__(self, cov, record_path: str, imports, reads) -> None:
        self._cov = cov
        self._record_path = record_path
        self._imports = imports
        self._reads = reads
        self._log = SessionLog()
        self._items: list = []
        self._deselected: set[str] = set()

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_protocol(self, item, nextitem):
        self._log.test_started(item.nodeid, item.fixturenames)
        self._cov.switch_context(item.nodeid)
        self._reads.switch(item.nodeid)
        try:
            return (yield)
        finally:
            self._cov.switch_context("")
            self._reads.switch("")

    @pytest.hookimpl(wrapper=True)
    def pytest_fixture_setup(self, fixturedef, request):
        start = time.perf_counter()
        outer = self._reads.current
        self._reads.switch(_read_context(fixturedef, outer))
        try:
            return (yield)
        finally:
            self._reads.switch(outer)
            self._log.fixture_set_up(fixturedef.argname, fixturedef.scope, time.perf_counter() - start)

    @pytest.hookimpl(wrapper=True)
    def pytest_make_collect_report(self, collector):
        if not isinstance(collector, pytest.Module):
            return (yield)
        outer = self._reads.current
        self._reads.switch(collection_context(collector.nodeid))
        try:
            return (yield)
        finally:
            self._reads.switch(outer)

    def pytest_runtest_logreport(self, report) -> None:
        self._log.test_phase(report.nodeid, report.when, report.duration, failed=report.failed)

    def pytest_collectreport(self, report) -> None:
        if report.failed:
            self._log.collection_failed(report.nodeid)

    def pytest_deselected(self, items) -> None:
        self._deselected.update(str(item.path) for item in items)

    def pytest_collection_finish(self, session) -> None:
        self._items = list(session.items)

    def pytest_sessionfinish(self, session) -> None:
        config = session.config
        facts = SessionFacts(
            core=core_from_sys_info(self._cov.sys_info()),
            collected=len(self._items),
            args=_explicit_positionals(config),
            rootdir=str(config.rootpath),
            inipath=str(config.inipath) if config.inipath else None,
            plugin_files=_files(config.pluginmanager.get_plugins()),
            module_files=_files(list(sys.modules.values())),
            test_files=tuple(sorted({str(item.path) for item in self._items})),
            deselected_files=tuple(sorted(self._deselected)),
            imports=self._imports.edges,
            module_paths=module_paths_of(sys.modules),
            reads=self._reads.reads,
        )
        with open(self._record_path, "w") as f:
            f.write(dump_record(self._log.finish(facts, tracked_files(facts.rootdir))))


def _read_context(fixturedef, outer: str) -> str:
    """A shared-scope fixture's setup is credited to its fixture context; any other setup keeps the test's context."""
    return shared_fixture_context(fixturedef.argname) if fixturedef.scope in SHARED_SCOPES else outer


def _files(modules) -> tuple[str, ...]:
    return tuple(path for path in (getattr(module, "__file__", None) for module in modules) if isinstance(path, str))


def _explicit_positionals(config) -> tuple[str, ...]:
    return tuple(config.known_args_namespace.file_or_dir)
