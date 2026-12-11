"""What the Measurement plugin does at each context switch and at the end of the session under each core."""

import os
from types import SimpleNamespace

import pytest

from mutate4py._measure_plugin import MeasurePlugin
from mutate4py._sysmon_session import SysmonSession

from ._sysmon_fakes import FakeMonitoring, RecordingData

TARGET = os.path.realpath("/proj/src/model.py")
NODE = "tests/test_a.py::test_one"


class FakeCoverage:
    """The parts of `coverage.Coverage` the plugin calls, logging each into a shared list."""

    def __init__(self, tracer: str, log: list) -> None:
        self._tracer = tracer
        self._log = log
        self.data = RecordingData()

    def sys_info(self):
        return [("version", "7.15.2"), ("core", self._tracer)]

    def switch_context(self, context: str) -> None:
        self._log.append(("switch", context))

    def get_data(self) -> RecordingData:
        self._log.append(("get_data",))
        return self.data


def _plugin(tracer: str, *, session: bool):
    log: list = []
    monitoring = FakeMonitoring(log=log)
    cov = FakeCoverage(tracer, log)
    sysmon = SysmonSession(monitoring, (TARGET,)) if session else None
    return MeasurePlugin(cov, "record.json", None, sysmon), cov, monitoring, log


def _run_protocol(plugin: MeasurePlugin, nodeid: str) -> None:
    item = SimpleNamespace(nodeid=nodeid, fixturenames=())
    hook = plugin.pytest_runtest_protocol(item, None)
    next(hook)
    with pytest.raises(StopIteration):
        hook.send(None)


@pytest.mark.unit
def test_with_a_session_each_context_switch_is_followed_by_re_arming_the_events():
    plugin, _, _, log = _plugin("SysMonitor", session=True)

    _run_protocol(plugin, NODE)

    assert log == [("switch", NODE), ("restart",), ("switch", ""), ("restart",)]


@pytest.mark.unit
@pytest.mark.parametrize("tracer", ["CTracer", "PyTracer", "SysMonitor"])
def test_without_a_session_the_context_switches_touch_no_monitoring(tracer):
    plugin, _, monitoring, log = _plugin(tracer, session=False)

    _run_protocol(plugin, NODE)

    assert log == [("switch", NODE), ("switch", "")]
    assert monitoring.tools == {}
    assert monitoring.restarts == 0


@pytest.mark.unit
def test_with_a_session_the_session_end_adds_the_annotate_lines_to_the_coverage_data():
    plugin, cov, monitoring, log = _plugin("SysMonitor", session=True)
    _run_protocol(plugin, NODE)
    code_line = monitoring.callback(monitoring.events.LINE)
    code = SimpleNamespace(co_filename=TARGET)
    code_line(code, 6)

    plugin._finish_sysmon()

    assert ("get_data",) in log
    assert cov.data.calls == [("context", ""), ("lines", {TARGET: [6]}), ("context", "")]
    assert monitoring.tools == {}


@pytest.mark.unit
def test_without_a_session_the_session_end_does_not_read_the_coverage_data():
    plugin, cov, _, log = _plugin("CTracer", session=False)

    plugin._finish_sysmon()

    assert ("get_data",) not in log
    assert cov.data.calls == []
