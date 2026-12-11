"""The pytest plugin inside the Measurement session: it forwards pytest's hooks and writes the record."""

import sys
import time

import pytest

from mutate4py._measure_record import (
    EMPTY_CONTEXT,
    SessionFacts,
    SessionLog,
    core_from_sys_info,
    dump_record,
    module_paths_of,
)

__all__ = ["MeasurePlugin"]


class MeasurePlugin:
    def __init__(self, cov, record_path: str, imports, sysmon=None) -> None:
        self._cov = cov
        self._record_path = record_path
        self._imports = imports
        self._sysmon = sysmon
        self._log = SessionLog()
        self._items: list = []

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_protocol(self, item, nextitem):
        self._log.test_started(item.nodeid, item.fixturenames, _code_files(item))
        self._switch_context(item.nodeid)
        try:
            return (yield)
        finally:
            self._switch_context(EMPTY_CONTEXT)

    def _switch_context(self, context: str) -> None:
        self._cov.switch_context(context)
        if self._sysmon is not None:
            self._sysmon.context_switched(context)

    def _finish_sysmon(self) -> None:
        if self._sysmon is not None:
            self._sysmon.finish(self._cov.get_data())

    @pytest.hookimpl(wrapper=True)
    def pytest_fixture_setup(self, fixturedef, request):
        start = time.perf_counter()
        try:
            return (yield)
        finally:
            self._log.fixture_set_up(fixturedef.argname, fixturedef.scope, time.perf_counter() - start)

    def pytest_runtest_logreport(self, report) -> None:
        self._log.test_phase(report.nodeid, report.when, report.duration, failed=report.failed)

    def pytest_collectreport(self, report) -> None:
        if report.failed:
            self._log.collection_failed(report.nodeid)

    def pytest_collection_finish(self, session) -> None:
        self._items = list(session.items)

    def pytest_sessionfinish(self, session) -> None:
        self._finish_sysmon()
        config = session.config
        facts = SessionFacts(
            core=core_from_sys_info(self._cov.sys_info()),
            collected=len(self._items),
            args=_explicit_positionals(config),
            rootdir=str(config.rootpath),
            plugin_files=_files(config.pluginmanager.get_plugins()),
            test_files=tuple(sorted({str(item.path) for item in self._items})),
            imports=self._imports.edges,
            module_paths=module_paths_of(sys.modules),
        )
        with open(self._record_path, "w") as f:
            f.write(dump_record(self._log.finish(facts)))


def _files(modules) -> tuple[str, ...]:
    return tuple(path for path in (getattr(module, "__file__", None) for module in modules) if isinstance(path, str))


def _code_files(item) -> tuple[str, ...]:
    """The files that hold a test's code: its function's file, and the file of each class in its class's MRO."""
    code = getattr(getattr(item, "function", None), "__code__", None)
    own = (code.co_filename,) if code else ()
    classes = getattr(getattr(item, "cls", None), "__mro__", ())
    return (*own, *_files(sys.modules.get(cls.__module__) for cls in classes))


def _explicit_positionals(config) -> tuple[str, ...]:
    return tuple(config.known_args_namespace.file_or_dir)
