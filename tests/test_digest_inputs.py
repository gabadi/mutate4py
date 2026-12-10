"""Unit tests for the digest inputs built from a session record (_digest_inputs.py)."""

import dataclasses
import os

import pytest

from mutate4py._digest_inputs import digest_inputs_from

from ._measurement_helpers import measurement_for

_CALC_FILE = "tests/test_calc.py"
_MORE_FILE = "tests/sub/test_more.py"
_F = "tests/test_calc.py::test_f"
_G = "tests/sub/test_more.py::test_g"
_RATES = "tests/data/rates.json"
_REQUESTED = {_F: ("tmp_path",), _G: ("tmp_path",)}


def _reading(record, reads, requested=_REQUESTED):
    return dataclasses.replace(record, requested=dict(requested), reads=reads)


def _write(root, files):
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)


@pytest.mark.unit
def test_all_test_files_are_relative_to_rootdir(digest_project):
    inputs = digest_inputs_from(digest_project.record, reach={})

    assert inputs.all_test_files == frozenset({_CALC_FILE, _MORE_FILE})
    assert inputs.rootdir == digest_project.root


@pytest.mark.unit
def test_each_test_file_carries_the_conftests_of_its_directory_chain(digest_project):
    inputs = digest_inputs_from(digest_project.record, reach={})

    assert inputs.conftests_for[_CALC_FILE] == ("tests/conftest.py",)
    assert inputs.conftests_for[_MORE_FILE] == ("tests/conftest.py",)


@pytest.mark.unit
def test_support_files_are_helpers_under_test_roots_plus_pytest_config(digest_project):
    inputs = digest_inputs_from(digest_project.record, reach={})

    assert inputs.support_files == frozenset({"tests/factories.py", "tests/helpers/factories.py", "pyproject.toml"})


@pytest.mark.unit
def test_a_data_file_read_by_a_test_is_a_data_file_of_its_test_file(digest_project):
    _write(digest_project.root, {_RATES: "{}"})
    record = _reading(digest_project.record, {_F: (str(digest_project.root / _RATES),)})

    inputs = digest_inputs_from(record, reach={})

    assert inputs.data_files_for == {_CALC_FILE: frozenset({_RATES})}
    assert _RATES not in inputs.support_files


@pytest.mark.unit
def test_a_data_file_no_test_reads_is_neither_a_support_file_nor_a_data_file(digest_project):
    _write(digest_project.root, {_RATES: "{}"})
    record = _reading(digest_project.record, {})

    inputs = digest_inputs_from(record, reach={})

    assert _RATES not in inputs.support_files
    assert not any(inputs.data_files_for.values())


@pytest.mark.unit
def test_a_python_file_no_test_reads_is_not_a_support_file(digest_project):
    _write(digest_project.root, {"tests/data/script.py": "x = 1\n"})

    inputs = digest_inputs_from(digest_project.record, reach={})

    assert "tests/data/script.py" not in inputs.support_files


@pytest.mark.unit
def test_a_file_read_outside_any_test_is_a_support_file_that_every_unit_digests(digest_project):
    _write(digest_project.root, {"tests/golden.txt": "x"})
    record = _reading(digest_project.record, {"": (str(digest_project.root / "tests/golden.txt"),)})

    inputs = digest_inputs_from(record, reach={})

    assert "tests/golden.txt" in inputs.support_files


@pytest.mark.unit
def test_a_file_read_through_a_shared_fixture_belongs_to_each_test_file_that_requests_it(digest_project):
    _write(digest_project.root, {_RATES: "{}"})
    requested = {_F: ("shared_db",), _G: ("shared_db",)}
    record = _reading(digest_project.record, {"fixture:shared_db": (str(digest_project.root / _RATES),)}, requested)

    inputs = digest_inputs_from(record, reach={})

    assert inputs.data_files_for == {_CALC_FILE: frozenset({_RATES}), _MORE_FILE: frozenset({_RATES})}


@pytest.mark.unit
def test_a_non_python_file_outside_the_test_roots_is_a_data_file_once_a_test_reads_it(digest_project):
    _write(digest_project.root, {"src/data.json": "{}", "acceptance/steps/table.json": "{}"})
    record = _reading(
        digest_project.record,
        {_F: (str(digest_project.root / "src/data.json"), str(digest_project.root / "acceptance/steps/table.json"))},
    )

    inputs = digest_inputs_from(record, reach={})

    assert inputs.data_files_for[_CALC_FILE] == frozenset({"src/data.json", "acceptance/steps/table.json"})


@pytest.mark.unit
def test_python_sources_manifest_sidecars_and_bytecode_are_never_data_files(digest_project):
    _write(
        digest_project.root,
        {
            "tests/data/helper.py": "x = 1\n",
            "tests/data/calc.py.manifest.json": "{}",
            "tests/__pycache__/test_calc.cpython-312.pyc": "x",
        },
    )
    root = digest_project.root
    record = _reading(
        digest_project.record,
        {
            _F: (
                str(root / "tests/data/helper.py"),
                str(root / "tests/data/calc.py.manifest.json"),
                str(root / "tests/__pycache__/test_calc.cpython-312.pyc"),
            )
        },
    )

    inputs = digest_inputs_from(record, reach={})

    assert not any(inputs.data_files_for.values())
    assert "tests/data/helper.py" not in inputs.support_files


@pytest.mark.unit
def test_a_file_outside_the_rootdir_is_never_a_data_file(digest_project):
    record = _reading(digest_project.record, {_F: ("/elsewhere/rates.json",)})

    inputs = digest_inputs_from(record, reach={})

    assert not any(inputs.data_files_for.values())


@pytest.mark.unit
def test_every_file_a_test_reads_in_the_record_is_a_data_file_of_its_test_file(digest_project):
    _write(digest_project.root, {_RATES: "{}"})
    record = _reading(digest_project.record, {_F: (str(digest_project.root / _RATES),)})

    inputs = digest_inputs_from(record, reach={})

    assert inputs.data_files_for == {_CALC_FILE: frozenset({_RATES})}


@pytest.mark.unit
def test_a_test_of_one_app_does_not_carry_the_data_another_app_reads(digest_project):
    _write(digest_project.root, {"apps/a/tests/data/rates.json": "{}", "apps/b/tests/data/other.json": "{}"})
    root = digest_project.root
    requested = {
        "apps/a/tests/unit/test_x.py::test_x": ("tmp_path",),
        "apps/b/tests/unit/test_y.py::test_y": ("tmp_path",),
    }
    record = _reading(
        digest_project.record,
        {
            "apps/a/tests/unit/test_x.py::test_x": (str(root / "apps/a/tests/data/rates.json"),),
            "apps/b/tests/unit/test_y.py::test_y": (str(root / "apps/b/tests/data/other.json"),),
        },
        requested,
    )

    inputs = digest_inputs_from(record, reach={})

    assert inputs.data_files_for["apps/a/tests/unit/test_x.py"] == frozenset({"apps/a/tests/data/rates.json"})
    assert inputs.data_files_for["apps/b/tests/unit/test_y.py"] == frozenset({"apps/b/tests/data/other.json"})


@pytest.mark.unit
def test_a_lockfile_is_never_a_support_file(digest_project):
    assert (digest_project.root / "uv.lock").is_file()

    inputs = digest_inputs_from(digest_project.record, reach={})

    assert "uv.lock" not in inputs.support_files


@pytest.mark.unit
def test_reach_is_passed_through_unchanged(digest_project):
    reach = {"/proj/src/calc.py": {2: frozenset({_CALC_FILE})}}

    inputs = digest_inputs_from(digest_project.record, reach=reach)

    assert inputs.reach == reach


@pytest.mark.unit
def test_measurement_reach_maps_each_covered_line_to_the_test_files_that_reached_it(digest_project):
    src = str(digest_project.root / "src" / "calc.py")
    measurement = measurement_for(
        src,
        {_F: [2], _G: [2], "": [1]},
        record=digest_project.record,
    )

    inputs = measurement.digest_inputs()

    assert inputs.reach[os.path.realpath(src)] == {
        1: frozenset(),
        2: frozenset({_CALC_FILE, _MORE_FILE}),
    }
    assert inputs.all_test_files == frozenset({_CALC_FILE, _MORE_FILE})


@pytest.mark.unit
def test_acceptance_helpers_and_source_files_never_enter_the_support_set(digest_project):
    inputs = digest_inputs_from(digest_project.record, reach={})

    assert not any(rel.startswith("acceptance/") for rel in inputs.support_files)
    assert "src/calc.py" not in inputs.support_files


@pytest.mark.unit
def test_a_manifest_sidecar_read_by_a_test_is_never_a_data_file(digest_project):
    _write(digest_project.root, {"tests/data/calc.py.manifest.json": "{}", _RATES: "{}"})
    root = digest_project.root
    record = _reading(
        digest_project.record,
        {_F: (str(root / "tests/data/calc.py.manifest.json"), str(root / _RATES))},
    )

    inputs = digest_inputs_from(record, reach={})

    assert inputs.data_files_for == {_CALC_FILE: frozenset({_RATES})}


@pytest.mark.unit
def test_pytest_cache_and_the_state_folder_are_never_data_files_even_when_read_before_they_exist(digest_project):
    root = digest_project.root
    record = _reading(
        digest_project.record,
        {
            _F: (str(root / ".pytest_cache/v/cache/lastfailed"), str(root / ".mutate4py/fingerprints.json")),
            "": (str(root / ".pytest_cache/v/cache/nodeids"),),
        },
    )

    inputs = digest_inputs_from(record, reach={})

    assert not any(inputs.data_files_for.values())
    assert not any(path.startswith((".pytest_cache", ".mutate4py")) for path in inputs.support_files)
