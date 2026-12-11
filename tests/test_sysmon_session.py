"""The sysmon session: the core choice, re-armed events, and the `__annotate__` lines coverage.py skips."""

import importlib.util
import os
import sys

import pytest
from coverage import CoverageData

from mutate4py import _sysmon_session
from mutate4py._measure_record import EMPTY_CONTEXT
from mutate4py._sysmon_session import SysmonSession, measurement_core, session_for

from ._sysmon_fakes import FakeMonitoring, RecordingData, code_named

TARGET = os.path.realpath("/proj/src/model.py")
OTHER = os.path.realpath("/proj/src/other.py")


def _session(monitoring: FakeMonitoring | None = None, include: tuple[str, ...] = (TARGET,)):
    monitoring = monitoring or FakeMonitoring()
    return SysmonSession(monitoring, include), monitoring


@pytest.mark.unit
@pytest.mark.parametrize(
    ("version", "core"),
    [
        ((3, 11, 9), "ctrace"),
        ((3, 12, 8), "ctrace"),
        ((3, 13, 99), "ctrace"),
        ((3, 14), "sysmon"),
        ((3, 14, 0), "sysmon"),
        ((3, 15, 2), "sysmon"),
        ((4, 0, 0), "sysmon"),
    ],
)
def test_the_measurement_core_is_sysmon_from_python_3_14_and_ctrace_before(version, core):
    assert measurement_core(version) == core


@pytest.mark.unit
def test_the_session_and_the_record_agree_on_the_empty_context():
    assert _sysmon_session.EMPTY_CONTEXT == EMPTY_CONTEXT


@pytest.mark.unit
def test_the_sysmon_core_gets_a_session_and_any_other_core_gets_none():
    monitoring = FakeMonitoring()

    session = session_for("sysmon", (TARGET,), monitoring)

    assert isinstance(session, SysmonSession)
    assert monitoring.tools == {3: "mutate4py"}
    for core in ("ctrace", "pytrace"):
        assert session_for(core, (TARGET,), FakeMonitoring()) is None


@pytest.mark.unit
def test_a_session_takes_tool_id_3_and_watches_function_starts():
    monitoring = FakeMonitoring()

    SysmonSession(monitoring, (TARGET,))

    assert monitoring.tools == {3: "mutate4py"}
    assert monitoring.global_events == {3: monitoring.events.PY_START}
    assert set(monitoring.callbacks) == {(3, monitoring.events.PY_START), (3, monitoring.events.LINE)}


@pytest.mark.unit
@pytest.mark.parametrize(
    ("taken", "expected"),
    [((3,), 4), ((3, 4), 5), ((3, 4, 5), 2), ((3, 4, 5, 2), 0)],
)
def test_a_session_takes_the_next_free_tool_id_and_leaves_the_coverage_one_alone(taken, expected):
    monitoring = FakeMonitoring(taken=(1, *taken))

    SysmonSession(monitoring, (TARGET,))

    assert expected in monitoring.tools
    assert monitoring.tools[1] == "someone else"


@pytest.mark.unit
def test_a_session_with_no_free_tool_id_fails_loudly():
    monitoring = FakeMonitoring(taken=(0, 1, 2, 3, 4, 5))

    with pytest.raises(RuntimeError, match="no sys.monitoring tool id is free"):
        SysmonSession(monitoring, (TARGET,))


@pytest.mark.unit
def test_a_context_switch_re_arms_every_disabled_event_once():
    session, monitoring = _session()

    session.context_switched("tests/test_a.py::test_one")
    session.context_switched("")

    assert monitoring.restarts == 2


@pytest.mark.unit
def test_an_annotate_function_of_a_measured_file_gets_line_events():
    session, monitoring = _session()
    code = code_named("__annotate__", TARGET)

    result = monitoring.callback(monitoring.events.PY_START)(code, 0)

    assert result is monitoring.DISABLE
    assert monitoring.local_events == [(3, code, monitoring.events.LINE)]


@pytest.mark.unit
@pytest.mark.parametrize(("name", "filename"), [("helper", TARGET), ("__annotate__", OTHER)])
def test_any_other_function_start_is_disabled_without_line_events(name, filename):
    session, monitoring = _session()

    result = monitoring.callback(monitoring.events.PY_START)(code_named(name, filename), 0)

    assert result is monitoring.DISABLE
    assert monitoring.local_events == []


@pytest.mark.unit
def test_a_line_is_kept_under_the_context_that_was_current_when_it_ran():
    session, monitoring = _session()
    code = code_named("__annotate__", TARGET)
    on_line = monitoring.callback(monitoring.events.LINE)
    data = RecordingData()

    assert on_line(code, 7) is monitoring.DISABLE
    session.context_switched("tests/test_a.py::test_one")
    on_line(code, 7)
    on_line(code, 9)
    session.finish(data)

    assert data.calls == [
        ("context", ""),
        ("lines", {TARGET: [7]}),
        ("context", "tests/test_a.py::test_one"),
        ("lines", {TARGET: [7, 9]}),
        ("context", ""),
    ]


@pytest.mark.unit
def test_finishing_with_no_annotate_line_adds_nothing_and_frees_the_tool_id():
    session, monitoring = _session()
    data = RecordingData()

    session.finish(data)

    assert data.calls == [("context", "")]
    assert monitoring.tools == {}
    assert monitoring.global_events == {3: 0}


@pytest.mark.unit
def test_the_path_of_a_line_is_the_real_path_of_the_file_the_code_came_from(tmp_path):
    real = tmp_path / "real.py"
    real.write_text("x = 1\n")
    link = tmp_path / "link.py"
    link.symlink_to(real)
    session, monitoring = _session(include=(str(real.resolve()),))
    data = RecordingData()

    code = code_named("__annotate__", str(link))
    monitoring.callback(monitoring.events.PY_START)(code, 0)
    monitoring.callback(monitoring.events.LINE)(code, 1)
    session.finish(data)

    assert data.calls[1] == ("lines", {str(real.resolve()): [1]})
    assert monitoring.local_events != []


@pytest.mark.unit
def test_finishing_adds_the_lines_to_coverage_data_under_their_contexts():
    session, monitoring = _session()
    code = code_named("__annotate__", TARGET)
    monitoring.callback(monitoring.events.LINE)(code, 4)
    session.context_switched("tests/test_a.py::test_one")
    monitoring.callback(monitoring.events.LINE)(code, 5)
    data = CoverageData(no_disk=True)

    session.finish(data)

    assert data.contexts_by_lineno(TARGET) == {4: [""], 5: ["tests/test_a.py::test_one"]}
    data.close(force=True)


MODEL_SOURCE = "import dataclasses\n\n\n@dataclasses.dataclass\nclass Point:\n    x: int\n    y: int\n"


@pytest.mark.unit
@pytest.mark.skipif(sys.version_info < (3, 14), reason="annotations run in `__annotate__` from Python 3.14")
def test_the_annotation_only_lines_of_a_dataclass_run_in_an_annotate_function_the_session_sees(tmp_path):
    path = tmp_path / "model.py"
    path.write_text(MODEL_SOURCE)
    session = SysmonSession(sys.monitoring, (str(path.resolve()),))
    data = CoverageData(no_disk=True)
    try:
        spec = importlib.util.spec_from_file_location("sysmon_session_model", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        session.finish(data)

    assert {6, 7} <= set(data.contexts_by_lineno(str(path.resolve())))
    data.close(force=True)
