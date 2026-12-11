"""The sysmon core gives the Measurement the same per-test line map as the ctrace core."""

import shutil
import sys
from pathlib import Path

import pytest

from mutate4py._measurement import MeasureRequest, Narrowed, Static, Uncovered, measure

FIXTURE = Path(__file__).parent / "fixtures" / "measure_parity"

pytestmark = pytest.mark.skipif(sys.version_info < (3, 14), reason="the sysmon core is the Measurement's from 3.14")


@pytest.fixture(scope="module")
def project(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("parity") / "project"
    shutil.copytree(FIXTURE, root)
    return root


def _measure(project: Path, core: str):
    scratch = project.parent / f"scratch-{core}"
    scratch.mkdir()
    return measure(
        MeasureRequest(
            cwd=str(project),
            pytest_args=("-q", "-p", "no:cacheprovider"),
            target_files=(str(project / "model.py"),),
            scratch_dir=str(scratch),
            core=core,
        )
    )


@pytest.fixture(scope="module")
def ctrace(project):
    return _measure(project, "ctrace")


@pytest.fixture(scope="module")
def sysmon(project):
    return _measure(project, "sysmon")


def _line_map(measurement, path: str):
    lines = range(1, len(Path(path).read_text().splitlines()) + 1)
    return {line: measurement.outcome(path, line) for line in lines}, measurement.empty_lines(path)


@pytest.mark.system
def test_the_sysmon_line_map_equals_the_ctrace_one_line_for_line(project, ctrace, sysmon):
    path = str(project / "model.py")

    assert (ctrace.core, sysmon.core) == ("ctrace", "sysmon")
    assert _line_map(sysmon, path) == _line_map(ctrace, path)


@pytest.mark.system
def test_a_line_that_several_tests_reach_keeps_each_of_them_under_sysmon(project, sysmon):
    path = str(project / "model.py")
    low, high, again = (
        "test_first.py::test_clamp_low",
        "test_first.py::test_clamp_high",
        "test_second.py::test_clamp_again",
    )

    assert sysmon.outcome(path, 27) == Narrowed(frozenset(f"tests/{name}" for name in (low, high, again)))
    assert sysmon.outcome(path, 29) == Narrowed(frozenset(f"tests/{name}" for name in (high, again)))
    assert sysmon.outcome(path, 28) == Narrowed(frozenset({f"tests/{low}"}))


@pytest.mark.system
def test_the_annotation_only_lines_are_static_under_sysmon_and_an_uncalled_body_is_uncovered(project, sysmon):
    path = str(project / "model.py")

    assert [isinstance(sysmon.outcome(path, line), Static) for line in (11, 19, 20)] == [True] * 3
    assert sysmon.outcome(path, 57) == Uncovered()
