"""Unit tests for the digest inputs built from a session record (_digest_inputs.py)."""

import os

import pytest

from mutate4py._digest_inputs import digest_inputs_from
from mutate4py._importing_tests import ALL

from ._measurement_helpers import measurement_for

_CALC_FILE = "tests/test_calc.py"
_MORE_FILE = "tests/sub/test_more.py"


@pytest.mark.unit
def test_all_test_files_are_relative_to_rootdir(digest_project):
    inputs = digest_inputs_from(digest_project.record, reach={})

    assert inputs.all_test_files == frozenset({_CALC_FILE, _MORE_FILE})
    assert inputs.rootdir == digest_project.root


@pytest.mark.unit
def test_reach_is_passed_through_unchanged(digest_project):
    reach = {"/proj/src/calc.py": {2: frozenset({_CALC_FILE})}}

    inputs = digest_inputs_from(digest_project.record, reach=reach)

    assert inputs.reach == reach


@pytest.mark.unit
def test_importing_tests_are_passed_through_and_default_to_none(digest_project):
    importing = {"/proj/src/calc.py": frozenset({_CALC_FILE}), "/proj/src/other.py": ALL}

    assert digest_inputs_from(digest_project.record, reach={}, importing=importing).importing == importing
    assert digest_inputs_from(digest_project.record, reach={}).importing == {}


@pytest.mark.unit
def test_measurement_reach_maps_each_covered_line_to_the_test_files_that_reached_it(digest_project):
    src = str(digest_project.root / "src" / "calc.py")
    measurement = measurement_for(
        src,
        {"tests/test_calc.py::test_f": [2], "tests/sub/test_more.py::test_g": [2], "": [1]},
        record=digest_project.record,
    )

    inputs = measurement.digest_inputs()

    assert inputs.reach[os.path.realpath(src)] == {
        1: frozenset(),
        2: frozenset({_CALC_FILE, _MORE_FILE}),
    }
    assert inputs.all_test_files == frozenset({_CALC_FILE, _MORE_FILE})
