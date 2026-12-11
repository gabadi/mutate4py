"""A rerun whose code and tests are unchanged skips the Measurement and the Mutants."""

import json
import os
import subprocess
import sys

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SKIPPED_LINE = "Measurement: skipped (code and tests unchanged since the last scored run)"

_KILLING_TESTS = (
    "from calc import f\n\n\ndef test_f():\n    assert f(2, 1)\n    assert not f(1, 2)\n    assert not f(1, 1)\n"
)
_SRC = "def f(a, b):\n    return a > b\n"
_SRC_WITH_UNREACHED_FUNCTION = _SRC + "\n\ndef h(a, b):\n    return a > b\n"


def _run(cwd, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "mutate4py", *args],
        capture_output=True,
        text=True,
        cwd=cwd,
        env={**os.environ, "PYTHONPATH": os.path.join(REPO_ROOT, "src")},
        timeout=240,
    )


def _project(root, tests: str, source: str = _SRC):
    (root / "tests").mkdir(exist_ok=True)
    (root / "calc.py").write_text(source)
    (root / "tests" / "test_calc.py").write_text(tests)


def _scored(root, *extra: str) -> subprocess.CompletedProcess:
    return _run(str(root), "calc.py", "--pytest-args", "-q tests", *extra)


def _write_unscored_manifest(root) -> None:
    """A 0.1.4-style sidecar: the Manifest of a file with no score blocks, as --update-manifest writes it."""
    assert _run(str(root), "calc.py", "--update-manifest", "--manifest-file").returncode == 0


def _sidecar_functions(root) -> dict[str, dict]:
    with open(root / "calc.py.manifest.json") as handle:
        return {fn["id"]: fn for fn in json.load(handle)["functions"]}


@pytest.mark.system
def test_a_rerun_with_nothing_changed_skips_the_measurement_and_writes_nothing(tmp_path):
    _project(tmp_path, _KILLING_TESTS)
    scored = _scored(tmp_path)
    assert scored.returncode == 0, scored.stdout + scored.stderr
    before = (tmp_path / "calc.py").read_bytes()

    rerun = _scored(tmp_path)

    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert SKIPPED_LINE in rerun.stdout
    assert "Mutation Report" not in rerun.stdout
    assert (tmp_path / "calc.py").read_bytes() == before
    assert not (tmp_path / "calc.py.bak").exists()


@pytest.mark.system
def test_an_edited_test_file_runs_the_mutants_again(tmp_path):
    _project(tmp_path, _KILLING_TESTS)
    assert _scored(tmp_path).returncode == 0
    (tmp_path / "tests" / "test_calc.py").write_text(_KILLING_TESTS + "\n# edited\n")

    rerun = _scored(tmp_path)

    assert SKIPPED_LINE not in rerun.stdout
    assert "Mutation Report" in rerun.stdout


@pytest.mark.system
def test_a_default_run_scores_every_unscored_function_of_a_014_sidecar(tmp_path):
    _project(tmp_path, _KILLING_TESTS, source=_SRC_WITH_UNREACHED_FUNCTION)
    _write_unscored_manifest(tmp_path)

    run = _scored(tmp_path, "--manifest-file")

    assert run.returncode == 0, run.stdout + run.stderr
    assert all("score" in fn for fn in _sidecar_functions(tmp_path).values())


@pytest.mark.system
def test_a_no_change_rerun_after_that_default_run_skips_the_measurement(tmp_path):
    _project(tmp_path, _KILLING_TESTS, source=_SRC_WITH_UNREACHED_FUNCTION)
    _write_unscored_manifest(tmp_path)
    assert _scored(tmp_path, "--manifest-file").returncode == 0

    rerun = _scored(tmp_path, "--manifest-file")

    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert SKIPPED_LINE in rerun.stdout


@pytest.mark.system
def test_an_unscored_function_no_test_reaches_is_scored_uncovered(tmp_path):
    _project(tmp_path, _KILLING_TESTS, source=_SRC_WITH_UNREACHED_FUNCTION)
    _write_unscored_manifest(tmp_path)
    assert _scored(tmp_path, "--manifest-file").returncode == 0

    assert _sidecar_functions(tmp_path)["func/h"]["score"] == {"killed": 0, "survived": 0, "uncovered": 1}


@pytest.mark.system
def test_an_edited_function_no_test_reaches_is_scored_so_the_next_run_skips(tmp_path):
    _project(tmp_path, _KILLING_TESTS, source=_SRC_WITH_UNREACHED_FUNCTION)
    assert _scored(tmp_path, "--manifest-file").returncode == 0
    (tmp_path / "calc.py").write_text(_SRC + "\n\ndef h(a, b):\n    return a < b\n")

    edit_run = _scored(tmp_path, "--manifest-file")
    rerun = _scored(tmp_path, "--manifest-file")

    assert edit_run.returncode == 0, edit_run.stdout + edit_run.stderr
    assert SKIPPED_LINE in rerun.stdout, rerun.stdout
    assert _sidecar_functions(tmp_path)["func/h"]["score"] == {"killed": 0, "survived": 0, "uncovered": 1}


@pytest.mark.system
def test_a_lockfile_edit_alone_skips_the_run(tmp_path):
    _project(tmp_path, _KILLING_TESTS)
    (tmp_path / "uv.lock").write_text("version = 1\n")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    assert _scored(tmp_path).returncode == 0
    (tmp_path / "uv.lock").write_text("version = 2\n")

    rerun = _scored(tmp_path)

    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert SKIPPED_LINE in rerun.stdout
    assert "Mutation Report" not in rerun.stdout


_BOX = "class Box:\n    SIZE = 3\n\n    def area(self):\n        return self.SIZE * self.SIZE\n"
_BOX_CHECKS = "from box import Box\n\n\nclass BoxChecks:\n    def test_area(self):\n        assert Box().area() == 9\n"


def _box_project_with_a_mixin_outside_the_collection_roots(root) -> None:
    """A git repository whose test class inherits its test from a mixin in `support/`, a folder on `pythonpath`."""
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for relpath, text in {
        "box.py": _BOX,
        "pytest.ini": "[pytest]\npythonpath = support\n",
        "tests/test_box.py": "from box_checks import BoxChecks\n\n\nclass TestBox(BoxChecks):\n    pass\n",
        "support/box_checks.py": _BOX_CHECKS,
    }.items():
        (root / relpath).parent.mkdir(parents=True, exist_ok=True)
        (root / relpath).write_text(text)


def _score_box(root) -> subprocess.CompletedProcess:
    return _run(str(root), "box.py", "--pytest-args", "-q tests")


@pytest.mark.system
def test_a_rerun_after_an_edit_to_a_test_code_file_outside_the_collection_roots_runs_the_mutants_again(tmp_path):
    _box_project_with_a_mixin_outside_the_collection_roots(tmp_path)
    scored = _score_box(tmp_path)
    assert scored.returncode == 0, scored.stdout + scored.stderr
    (tmp_path / "support" / "box_checks.py").write_text(_BOX_CHECKS.replace(" == 9", " > 0"))

    rerun = _score_box(tmp_path)

    assert SKIPPED_LINE not in rerun.stdout
    assert "Mutation Report" in rerun.stdout
    assert rerun.returncode == 3, rerun.stdout + rerun.stderr


@pytest.mark.system
def test_a_rerun_with_no_edit_to_a_test_code_file_outside_the_collection_roots_skips_the_measurement(tmp_path):
    _box_project_with_a_mixin_outside_the_collection_roots(tmp_path)
    assert _score_box(tmp_path).returncode == 0

    rerun = _score_box(tmp_path)

    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert SKIPPED_LINE in rerun.stdout
