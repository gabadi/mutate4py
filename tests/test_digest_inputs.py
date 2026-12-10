"""Unit tests for the digest inputs built from a session record (_digest_inputs.py)."""

import dataclasses
import os

import pytest

from mutate4py._digest_inputs import digest_inputs_from

from ._measurement_helpers import measurement_for

_CALC_FILE = "tests/test_calc.py"
_MORE_FILE = "tests/sub/test_more.py"
_RATES = "tests/data/rates.json"


def _write(root, files):
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)


def _collecting(digest_project, *rels):
    return dataclasses.replace(digest_project.record, test_files=tuple(str(digest_project.root / rel) for rel in rels))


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
def test_a_data_file_under_a_collected_test_folder_is_a_data_file_of_every_unit(digest_project):
    _write(digest_project.root, {_RATES: "{}"})

    inputs = digest_inputs_from(digest_project.record, reach={})

    assert inputs.data_files == frozenset({_RATES})
    assert _RATES not in inputs.support_files


@pytest.mark.unit
def test_a_data_file_outside_the_collected_test_folders_is_no_data_file(digest_project):
    _write(digest_project.root, {"apps/a/tests/data/rates.json": "{}", "src/data.json": "{}"})

    inputs = digest_inputs_from(digest_project.record, reach={})

    assert inputs.data_files == frozenset()


@pytest.mark.unit
def test_a_test_file_takes_the_outermost_tests_folder_above_it_as_its_data_root(digest_project):
    _write(digest_project.root, {"apps/a/tests/unit/data.json": "{}", "apps/a/tests/data/rates.json": "{}"})
    record = _collecting(digest_project, "apps/a/tests/unit/test_x.py")

    inputs = digest_inputs_from(record, reach={})

    assert inputs.data_files == frozenset({"apps/a/tests/unit/data.json", "apps/a/tests/data/rates.json"})


@pytest.mark.unit
def test_a_subfolder_holding_a_collected_test_file_keeps_its_data_files(digest_project):
    _write(digest_project.root, {_RATES: "{}", "tests/sub/data.json": "{}"})

    inputs = digest_inputs_from(digest_project.record, reach={})

    assert inputs.data_files == frozenset({_RATES, "tests/sub/data.json"})


@pytest.mark.unit
def test_outside_git_a_subfolder_whose_test_files_none_were_collected_is_no_data_file(digest_project):
    _write(
        digest_project.root,
        {
            _RATES: "{}",
            "tests/browser/test_page.py": "def test_page():\n    pass\n",
            "tests/browser/data/page.json": "{}",
        },
    )

    inputs = digest_inputs_from(digest_project.record, reach={})

    assert inputs.data_files == frozenset({_RATES})


@pytest.mark.unit
def test_inside_git_a_subfolder_whose_test_files_none_were_collected_is_no_data_file(digest_project, monkeypatch):
    _write(digest_project.root, {_RATES: "{}"})
    tracked = frozenset({_RATES, _CALC_FILE, _MORE_FILE, "tests/browser/test_page.py", "tests/browser/data/page.json"})
    monkeypatch.setattr("mutate4py._digest_inputs.tracked_files", lambda _rootdir: tracked)

    inputs = digest_inputs_from(digest_project.record, reach={})

    assert inputs.data_files == frozenset({_RATES})


@pytest.mark.unit
@pytest.mark.parametrize("ignored", ["tests/browser", "tests/browser/test_page.py", "tests"])
def test_a_subfolder_an_ignore_path_reaches_keeps_its_data_files(digest_project, ignored):
    _write(
        digest_project.root,
        {
            _RATES: "{}",
            "tests/browser/test_page.py": "def test_page():\n    pass\n",
            "tests/browser/data/page.json": "{}",
        },
    )
    record = dataclasses.replace(digest_project.record, ignored_paths=(str(digest_project.root / ignored),))

    inputs = digest_inputs_from(record, reach={})

    assert inputs.data_files == frozenset({_RATES, "tests/browser/data/page.json"})


@pytest.mark.unit
def test_an_ignore_path_elsewhere_leaves_an_uncollected_subfolder_out(digest_project):
    _write(
        digest_project.root,
        {
            _RATES: "{}",
            "tests/browser/test_page.py": "def test_page():\n    pass\n",
            "tests/browser/data/page.json": "{}",
        },
    )
    record = dataclasses.replace(digest_project.record, ignored_paths=(str(digest_project.root / "tests/helpers"),))

    inputs = digest_inputs_from(record, reach={})

    assert inputs.data_files == frozenset({_RATES})


@pytest.mark.unit
@pytest.mark.parametrize("disabler", [{"custom_collect_hooks": True}, {"ignored_globs": ("tests/*_slow.py",)}])
def test_a_collect_hook_or_ignore_glob_keeps_every_uncollected_subfolder(digest_project, disabler):
    _write(
        digest_project.root,
        {
            _RATES: "{}",
            "tests/browser/test_page.py": "def test_page():\n    pass\n",
            "tests/browser/data/page.json": "{}",
        },
    )
    record = dataclasses.replace(digest_project.record, **disabler)

    inputs = digest_inputs_from(record, reach={})

    assert inputs.data_files == frozenset({_RATES, "tests/browser/data/page.json"})


@pytest.mark.unit
def test_a_test_file_directly_in_rootdir_adds_no_folder(digest_project):
    _write(digest_project.root, {"data.json": "{}"})
    record = _collecting(digest_project, "test_top.py")

    inputs = digest_inputs_from(record, reach={})

    assert inputs.data_files == frozenset()


@pytest.mark.unit
def test_outside_git_python_sidecars_bytecode_tool_state_and_dotfiles_are_never_data_files(digest_project):
    _write(
        digest_project.root,
        {
            _RATES: "{}",
            "tests/data/helper.py": "x = 1\n",
            "tests/data/calc.py.manifest.json": "{}",
            "tests/__pycache__/test_calc.cpython-312.pyc": "x",
            "tests/.pytest_cache/v/cache/lastfailed": "{}",
            "tests/.mutate4py/fingerprints.json": "{}",
            "tests/data/.hidden.json": "{}",
        },
    )

    inputs = digest_inputs_from(digest_project.record, reach={})

    assert inputs.data_files == frozenset({_RATES})


@pytest.mark.unit
def test_inside_git_only_tracked_data_under_a_collected_folder_is_a_data_file(digest_project, monkeypatch):
    _write(digest_project.root, {_RATES: "{}", "tests/data/scratch.json": "{}", "apps/a/tests/data/rates.json": "{}"})
    tracked = frozenset(
        {
            _RATES,
            "tests/data/helper.py",
            "tests/data/calc.py.manifest.json",
            "tests/.pytest_cache/v/cache/lastfailed",
            "apps/a/tests/data/rates.json",
            "uv.lock",
            _CALC_FILE,
            _MORE_FILE,
        }
    )
    monkeypatch.setattr("mutate4py._digest_inputs.tracked_files", lambda _rootdir: tracked)

    inputs = digest_inputs_from(digest_project.record, reach={})

    assert inputs.data_files == frozenset({_RATES})


@pytest.mark.unit
def test_a_python_file_in_a_data_folder_is_not_a_support_file(digest_project):
    _write(digest_project.root, {"tests/data/script.py": "x = 1\n"})

    inputs = digest_inputs_from(digest_project.record, reach={})

    assert "tests/data/script.py" not in inputs.support_files


@pytest.mark.unit
def test_a_lockfile_is_never_a_support_file(digest_project):
    assert (digest_project.root / "uv.lock").is_file()

    inputs = digest_inputs_from(digest_project.record, reach={})

    assert "uv.lock" not in inputs.support_files


@pytest.mark.unit
@pytest.mark.parametrize("lockfile", ["uv.lock", "poetry.lock", "pdm.lock", "Pipfile.lock"])
def test_a_lockfile_under_a_collected_test_folder_is_no_data_file(digest_project, lockfile):
    _write(digest_project.root, {f"tests/data/{lockfile}": "version = 1\n", _RATES: "{}"})

    inputs = digest_inputs_from(digest_project.record, reach={})

    assert inputs.data_files == frozenset({_RATES})


@pytest.mark.unit
def test_outside_git_venv_and_node_modules_under_a_test_root_are_no_data_files(digest_project):
    _write(
        digest_project.root,
        {_RATES: "{}", "tests/venv/lib/pkg.json": "{}", "tests/node_modules/dep/index.json": "{}"},
    )

    inputs = digest_inputs_from(digest_project.record, reach={})

    assert inputs.data_files == frozenset({_RATES})


@pytest.mark.unit
def test_a_measurement_lists_the_git_paths_once_for_all_its_digest_inputs(digest_project, monkeypatch):
    listings = []

    def listed(rootdir):
        listings.append(rootdir)
        return frozenset()

    monkeypatch.setattr("mutate4py._digest_inputs.tracked_files", listed)
    src = str(digest_project.root / "src" / "calc.py")
    measurement = measurement_for(src, {"tests/test_calc.py::test_f": [2]}, record=digest_project.record)

    measurement.digest_inputs()
    measurement.digest_inputs()

    assert len(listings) == 1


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
        {"tests/test_calc.py::test_f": [2], "tests/sub/test_more.py::test_g": [2], "": [1]},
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
