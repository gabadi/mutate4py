"""Which coverage.py core the Measurement session is told to run under, and the check that it ran under it."""

import json
import logging
import os
import subprocess
import sys

import pytest

from ._measurement_helpers import record_for
from mutate4py import _measurement as measurement_mod
from mutate4py._measure_record import dump_record
from mutate4py._measurement import CoverageCoreRefused, MeasureRequest, MeasurementFailed, check_core, measure
from mutate4py._sysmon_session import NO_FREE_TOOL_ID_EXIT, measurement_core


def _request(tmp_path, **overrides) -> MeasureRequest:
    return MeasureRequest(
        cwd=str(tmp_path),
        pytest_args=("-q",),
        target_files=("calc.py",),
        scratch_dir=str(tmp_path),
        **overrides,
    )


def _sessions(monkeypatch, *outcomes):
    """Stand in for the session process: each call answers with the next (return code, record core) pair."""
    calls = []

    def fake_run_session(request, files):
        calls.append((request.core, sorted(name for name in files if os.path.exists(files[name]))))
        returncode, ran = outcomes[len(calls) - 1]
        if ran is not None:
            with open(files["record_file"], "w") as f:
                f.write(dump_record(record_for(core=ran)))
        with open(files["data_file"], "w"):
            pass
        return subprocess.CompletedProcess([], returncode, b"", b""), 0.1

    monkeypatch.setattr(measurement_mod, "_run_session", fake_run_session)
    return calls


@pytest.mark.unit
def test_a_request_asks_for_the_core_that_suits_this_python_unless_told_otherwise(tmp_path):
    assert _request(tmp_path).core == measurement_core(sys.version_info)
    assert _request(tmp_path, core="pytrace").core == "pytrace"


@pytest.mark.unit
@pytest.mark.parametrize("core", ["ctrace", "sysmon"])
def test_the_session_gets_the_request_core_in_its_config_and_its_environment(tmp_path, monkeypatch, core):
    spawned = []

    def fake_run(argv, **kwargs):
        spawned.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(measurement_mod.subprocess, "run", fake_run)
    monkeypatch.setenv("COVERAGE_CORE", "pytrace")
    files = {name: str(tmp_path / name) for name in ("config_file", "data_file", "record_file")}

    measurement_mod._run_session(_request(tmp_path, core=core), files)

    config = json.loads((tmp_path / "config_file").read_text())
    assert config["core"] == core
    assert spawned[0][1]["env"]["COVERAGE_CORE"] == core


@pytest.mark.unit
@pytest.mark.parametrize(
    ("asked", "ran"),
    [("sysmon", "sysmon"), ("ctrace", "ctrace"), ("pytrace", "pytrace"), ("ctrace", "pytrace")],
)
def test_a_core_that_is_the_one_asked_for_passes_and_pytrace_stands_in_for_a_missing_c_tracer(asked, ran):
    check_core(asked, ran)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("asked", "ran"),
    [
        ("sysmon", "ctrace"),
        ("sysmon", "pytrace"),
        ("ctrace", "sysmon"),
        ("pytrace", "ctrace"),
        ("pytrace", "sysmon"),
        ("sysmon", "unknown"),
    ],
)
def test_a_core_other_than_the_one_asked_for_is_refused_and_names_both_cores_and_the_fix(asked, ran):
    with pytest.raises(CoverageCoreRefused) as refused:
        check_core(asked, ran)

    assert (refused.value.asked, refused.value.ran) == (asked, ran)
    message = str(refused.value)
    assert f"{asked} core" in message
    assert f"{ran} core" in message
    assert "COVERAGE_CORE" in message


@pytest.mark.unit
def test_a_session_that_ran_under_another_core_than_asked_is_refused(tmp_path, monkeypatch):
    calls = _sessions(monkeypatch, (0, "ctrace"))

    with pytest.raises(CoverageCoreRefused):
        measure(_request(tmp_path, core="sysmon"))

    assert [core for core, _ in calls] == ["sysmon"]


@pytest.mark.unit
def test_a_session_that_ran_under_the_core_asked_for_gives_its_measurement(tmp_path, monkeypatch):
    _sessions(monkeypatch, (0, "sysmon"))

    assert measure(_request(tmp_path, core="sysmon")).core == "sysmon"


@pytest.mark.unit
def test_a_failed_session_is_reported_as_failed_not_as_a_core_mismatch(tmp_path, monkeypatch):
    _sessions(monkeypatch, (1, "ctrace"))

    with pytest.raises(MeasurementFailed):
        measure(_request(tmp_path, core="sysmon"))


@pytest.mark.unit
def test_a_session_that_finds_no_free_tool_id_runs_again_under_ctrace_from_clean_files(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    calls = _sessions(monkeypatch, (NO_FREE_TOOL_ID_EXIT, None), (0, "ctrace"))

    measurement = measure(_request(tmp_path, core="sysmon"))

    assert calls == [("sysmon", []), ("ctrace", [])]
    assert measurement.core == "ctrace"
    assert "no sys.monitoring tool id is free" in caplog.text
    assert "ctrace core" in caplog.text


@pytest.mark.unit
def test_a_session_that_finds_a_tool_id_is_run_once_and_says_nothing(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    calls = _sessions(monkeypatch, (0, "sysmon"))

    measure(_request(tmp_path, core="sysmon"))

    assert [core for core, _ in calls] == ["sysmon"]
    assert caplog.text == ""


@pytest.mark.unit
def test_a_session_that_finds_no_free_tool_id_a_second_time_is_run_no_third_time(tmp_path, monkeypatch):
    calls = _sessions(monkeypatch, (NO_FREE_TOOL_ID_EXIT, None), (NO_FREE_TOOL_ID_EXIT, None))

    with pytest.raises(MeasurementFailed):
        measure(_request(tmp_path, core="sysmon"))

    assert [core for core, _ in calls] == ["sysmon", "ctrace"]


@pytest.mark.system
@pytest.mark.skipif(sys.version_info < (3, 14), reason="the sysmon core is the Measurement's from 3.14")
def test_a_session_whose_interpreter_has_no_free_tool_id_falls_back_to_ctrace(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    hook = tmp_path / "hook"
    hook.mkdir()
    (hook / "sitecustomize.py").write_text(
        "import sys\nfor tool in (3, 4, 5):\n    sys.monitoring.use_tool_id(tool, 'squatter')\n"
    )
    project = tmp_path / "project"
    (project / "tests").mkdir(parents=True)
    (project / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    (project / "tests" / "test_calc.py").write_text(
        "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
    )
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(hook), str(project)]))

    measurement = measure(
        MeasureRequest(
            cwd=str(project),
            pytest_args=("-q", "-p", "no:cacheprovider", "tests"),
            target_files=(str(project / "calc.py"),),
            scratch_dir=str(scratch),
            core="sysmon",
        )
    )

    assert measurement.core == "ctrace"
    assert measurement.tests == 1
    assert "no sys.monitoring tool id is free" in caplog.text
