"""Which coverage.py core the Measurement session is told to run under."""

import json
import subprocess
import sys

import pytest

from mutate4py import _measurement as measurement_mod
from mutate4py._measurement import MeasureRequest
from mutate4py._sysmon_session import measurement_core


def _request(tmp_path, **overrides) -> MeasureRequest:
    return MeasureRequest(
        cwd=str(tmp_path),
        pytest_args=("-q",),
        target_files=("calc.py",),
        scratch_dir=str(tmp_path),
        **overrides,
    )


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
