"""`outside_roots`, `Measurement.test_code_files` and the runner's list of code files outside the collection roots."""

import os
import shlex
from types import SimpleNamespace

import pytest

from mutate4py._runner import _unfingerprinted_code_files
from mutate4py._tests_fingerprint import outside_roots
from ._measurement_helpers import measurement_for, record_for


def _layout(tmp_path):
    for name in ("tests/test_box.py", "support/box_checks.py", "tests/box_checks.py", "testsupport/x.py"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("VALUE = 1\n")
    return str(tmp_path.resolve())


@pytest.mark.unit
def test_a_file_under_a_collection_root_is_inside_it(tmp_path):
    cwd = _layout(tmp_path)

    assert outside_roots(cwd, "tests", [os.path.join(cwd, "tests", "box_checks.py")]) == []


@pytest.mark.unit
def test_a_file_that_no_collection_root_holds_is_outside(tmp_path):
    cwd = _layout(tmp_path)
    mixin = os.path.join(cwd, "support", "box_checks.py")

    assert outside_roots(cwd, "tests", [os.path.join(cwd, "tests", "box_checks.py"), mixin]) == [mixin]


@pytest.mark.unit
def test_a_directory_with_the_name_of_a_root_as_its_prefix_is_not_inside_the_root(tmp_path):
    cwd = _layout(tmp_path)
    sibling = os.path.join(cwd, "testsupport", "x.py")

    assert outside_roots(cwd, "tests", [sibling]) == [sibling]


@pytest.mark.unit
def test_a_file_is_inside_the_root_that_is_the_file_itself(tmp_path):
    cwd = _layout(tmp_path)
    module = os.path.join(cwd, "tests", "test_box.py")

    assert outside_roots(cwd, "tests/test_box.py", [module]) == []


@pytest.mark.unit
def test_a_file_is_inside_any_one_of_several_roots(tmp_path):
    cwd = _layout(tmp_path)
    inside = os.path.join(cwd, "support", "box_checks.py")

    assert outside_roots(cwd, "tests support", [inside, os.path.join(cwd, "testsupport", "x.py")]) == [
        os.path.join(cwd, "testsupport", "x.py")
    ]


@pytest.mark.unit
def test_with_no_root_given_the_whole_cwd_is_the_root(tmp_path):
    cwd = _layout(tmp_path)

    assert outside_roots(cwd, "", [os.path.join(cwd, "support", "box_checks.py")]) == []


@pytest.mark.unit
def test_a_root_that_is_a_symlink_holds_the_files_of_its_target(tmp_path):
    cwd = _layout(tmp_path)
    (tmp_path / "linked").symlink_to(tmp_path / "support", target_is_directory=True)

    assert outside_roots(cwd, "linked", [os.path.join(cwd, "support", "box_checks.py")]) == []


@pytest.mark.unit
def test_the_files_come_back_in_the_order_they_were_given(tmp_path):
    cwd = _layout(tmp_path)
    given = [os.path.join(cwd, "testsupport", "x.py"), os.path.join(cwd, "support", "box_checks.py")]

    assert outside_roots(cwd, "tests", given) == given


@pytest.mark.unit
def test_the_test_code_files_of_a_measurement_are_the_sorted_files_of_all_its_tests_without_repeats():
    record = record_for(
        test_code_files={
            "tests/test_a.py::test_x": ("/proj/support/b.py", "/proj/support/a.py"),
            "tests/test_a.py::test_y": ("/proj/support/b.py",),
            "tests/test_b.py::test_z": (),
        }
    )

    assert measurement_for("/proj/calc.py", {"tests/test_a.py::test_x": [1]}, record=record).test_code_files == (
        "/proj/support/a.py",
        "/proj/support/b.py",
    )


@pytest.mark.unit
def test_the_test_code_files_of_a_measurement_with_none_recorded_are_empty():
    assert measurement_for("/proj/calc.py", {"tests/test_a.py::test_x": [1]}).test_code_files == ()


def _request(cwd, *pytest_args):
    return SimpleNamespace(cwd=cwd, pytest_args=list(pytest_args))


def _outcome(*files):
    return SimpleNamespace(measurement=SimpleNamespace(test_code_files=tuple(files)))


@pytest.mark.unit
def test_a_scored_run_hands_back_the_code_files_that_the_fingerprint_does_not_hash(tmp_path):
    cwd = _layout(tmp_path)
    mixin = os.path.join(cwd, "support", "box_checks.py")
    outcome = _outcome(os.path.join(cwd, "tests", "box_checks.py"), mixin)

    assert _unfingerprinted_code_files(_request(cwd, "-q", "tests"), outcome, object()) == [mixin]


@pytest.mark.unit
def test_a_run_that_scored_nothing_hands_back_no_code_file(tmp_path):
    cwd = _layout(tmp_path)
    outcome = _outcome(os.path.join(cwd, "support", "box_checks.py"))

    assert _unfingerprinted_code_files(_request(cwd, "tests"), outcome, None) == []


@pytest.mark.unit
def test_a_pytest_argument_with_a_space_stays_one_root_when_the_arguments_are_joined(tmp_path):
    cwd = _layout(tmp_path)
    spaced = tmp_path / "my tests"
    spaced.mkdir()
    (spaced / "box_checks.py").write_text("VALUE = 1\n")
    code_file = os.path.join(cwd, "my tests", "box_checks.py")

    assert shlex.split(shlex.join(["my tests"])) == ["my tests"]
    assert _unfingerprinted_code_files(_request(cwd, "my tests"), _outcome(code_file), object()) == []
