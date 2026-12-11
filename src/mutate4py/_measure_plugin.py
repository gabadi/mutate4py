"""The pytest plugin inside the Measurement session: it forwards pytest's hooks and writes the record."""

import os
import sys
import time
from types import ModuleType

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
        self._deselected: set[str] = set()

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_protocol(self, item, nextitem):
        self._log.test_started(item.nodeid, item.fixturenames)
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

    def pytest_deselected(self, items) -> None:
        self._deselected.update(str(item.path) for item in items)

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
            inipath=str(config.inipath) if config.inipath else None,
            plugin_files=_files(config.pluginmanager.get_plugins()),
            module_files=_files(list(sys.modules.values())),
            test_files=tuple(sorted({str(item.path) for item in self._items})),
            deselected_files=tuple(sorted(self._deselected)),
            imports=self._imports.edges,
            module_paths=module_paths_of(sys.modules),
            ignored_paths=_ignore_list(config, "ignore", "collect_ignore"),
            ignored_globs=_ignore_list(config, "ignore_glob", "collect_ignore_glob"),
            norecursedirs=tuple(config.getini("norecursedirs")),
            python_files=tuple(config.getini("python_files")),
            custom_collect_hooks=_custom_collect_hooks(config),
        )
        with open(self._record_path, "w") as f:
            f.write(dump_record(self._log.finish(facts)))


def _files(modules) -> tuple[str, ...]:
    return tuple(path for path in (getattr(module, "__file__", None) for module in modules) if isinstance(path, str))


def _explicit_positionals(config) -> tuple[str, ...]:
    return tuple(config.known_args_namespace.file_or_dir)


def _ignore_list(config, option: str, conftest_attribute: str) -> tuple[str, ...]:
    """The --ignore or --ignore-glob values, and each conftest's collect_ignore values joined to its folder."""
    listed = [os.path.abspath(value) for value in config.getoption(option) or ()]
    for conftest in _conftests(config):
        base = os.path.dirname(conftest.__file__)
        listed.extend(os.path.join(base, value) for value in getattr(conftest, conftest_attribute, ()))
    return tuple(listed)


def _conftests(config) -> list:
    return [
        plugin
        for plugin in config.pluginmanager.get_plugins()
        if os.path.basename(getattr(plugin, "__file__", None) or "") == "conftest.py"
    ]


_COLLECT_HOOKS = (
    "pytest_ignore_collect",
    "pytest_collect_directory",
    "pytest_collect_file",
    "pytest_pycollect_makemodule",
)


def _custom_collect_hooks(config) -> bool:
    """Whether a plugin outside pytest itself hooks collection, so no folder can be told apart by its tests alone."""
    return any(_hooks_collection(plugin) for plugin in config.pluginmanager.get_plugins())


def _hooks_collection(plugin) -> bool:
    return (
        isinstance(plugin, ModuleType)
        and not plugin.__name__.startswith("_pytest")
        and any(hasattr(plugin, hook) for hook in _COLLECT_HOOKS)
    )
