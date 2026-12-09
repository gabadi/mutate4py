"""Run-level system tests for the Baseline and per-Mutant overhead in a run's Mutation Report."""

import logging
import os
import re

import pytest

from ._measurement_helpers import measurement_for
from ._pytest_project_helpers import write_always_failing_pytest_project, write_always_passing_pytest_project
from mutate4py._discovery import discover_sites
from mutate4py._runner import RunMutationsRequest, run_mutations

SRC = "def f(a, b):\n    return a > b\n"


def _write_source(tmp_path) -> str:
    src_path = str(tmp_path / "calc.py")
    with open(src_path, "w") as f:
        f.write(SRC)
    return src_path


def _write_suite_that_imports_calc(tmp_path) -> list[str]:
    """A suite that imports calc and calls f, so a real Measurement of it reaches f's line."""
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir(exist_ok=True)
    (tests_dir / "test_calc.py").write_text("from calc import f\n\n\ndef test_f():\n    assert f(2, 1)\n")
    return ["-q", "tests"]


def _request(tmp_path, src_path, pytest_args, measurement=None) -> RunMutationsRequest:
    return RunMutationsRequest(
        path=src_path,
        source=SRC,
        pytest_args=pytest_args,
        timeout_factor=10,
        warning_threshold=1000,
        cwd=str(tmp_path),
        measurement=measurement,
    )


@pytest.mark.system
def test_run_mutations_reports_per_mutant_overhead(tmp_path, caplog):
    """A run with no injected Measurement prints its own per-Mutant overhead line, checked by shape only."""
    caplog.set_level(logging.INFO)
    src_path = _write_source(tmp_path)
    pytest_args = _write_suite_that_imports_calc(tmp_path)

    rc = run_mutations(_request(tmp_path, src_path, pytest_args))

    assert rc == 3
    output = "\n".join(caplog.messages)
    match = re.search(r"^Per-Mutant overhead: (\d+\.\d\ds)$", output, re.MULTILINE)
    assert match, f"no 'Per-Mutant overhead:' line found in:\n{output}"


@pytest.mark.system
def test_run_mutations_omits_overhead_when_the_measurement_is_injected(tmp_path, caplog):
    """An injected Measurement was taken by the caller, so the run prints no overhead line it did not measure."""
    caplog.set_level(logging.INFO)
    src_path = _write_source(tmp_path)
    pytest_args = write_always_passing_pytest_project(str(tmp_path))
    measurement = measurement_for(os.path.abspath(src_path), {"": [s.line for s in discover_sites(SRC)]}, wall=0.01)

    rc = run_mutations(_request(tmp_path, src_path, pytest_args, measurement))

    assert rc == 3
    assert "Per-Mutant overhead:" not in caplog.text


@pytest.mark.system
def test_run_mutations_measurement_failure_exits_1(tmp_path, caplog):
    """A failing suite under the Measurement gives the run no Baseline, so it stops before any Mutant."""
    caplog.set_level(logging.INFO)
    src_path = _write_source(tmp_path)
    pytest_args = write_always_failing_pytest_project(str(tmp_path))

    rc = run_mutations(_request(tmp_path, src_path, pytest_args))

    assert rc == 1
    assert "baseline failed: " in caplog.text
    assert [r.levelno for r in caplog.records if "baseline failed" in r.getMessage()] == [logging.INFO]
    assert "tests/test_always_fails.py::test_fail" in caplog.text
    assert "Mutation Report" not in caplog.text
    assert not os.path.exists(src_path + ".bak")
