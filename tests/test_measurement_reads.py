"""`measure()` on a git project: which data files each unit's tests digest hashes, and what each edit re-scores."""

import subprocess
import textwrap
from pathlib import Path

import pytest

from mutate4py._fresh_digests import fresh_digests
from mutate4py._measurement import MeasureRequest, measure

CALC = Path("src", "calc.py")
UNITS = {"func/f", "func/g"}
PROJECT = {
    "pytest.ini": "[pytest]\npythonpath = src\n",
    ".gitignore": "tests/unit/ignored.json\n",
    "uv.lock": "version = 1\n",
    "src/calc.py": "def f(a):\n    return a + 1\n\n\ndef g(a):\n    return a * 2\n",
    "tests/unit/test_calc.py": "from calc import f\n\n\ndef test_f():\n    assert f(1) == 2\n",
    "tests/unit/test_more.py": "from calc import g\n\n\ndef test_g():\n    assert g(2) == 4\n",
    "tests/unit/data/rates.json": '{"rate": 1}\n',
    "tests/unit/ignored.json": '{"local": true}\n',
    "tests/browser/test_page.py": "def test_page():\n    assert True\n",
    "tests/browser/data/page.json": '{"page": 1}\n',
}
SUBPROCESS_READ = textwrap.dedent(
    """\
    import subprocess
    import sys
    from pathlib import Path

    from calc import g


    def test_g():
        data = Path(__file__).parent / "data" / "rates.json"
        subprocess.run([sys.executable, "-c", "import sys; open(sys.argv[1]).read()", str(data)], check=True)
        assert g(2) == 4
    """
)

_TOOL_TESTS = {
    "pytest.ini": "[pytest]\npythonpath = src\n",
    "src/calc.py": PROJECT["src/calc.py"],
    "tests/test_tool.py": "from calc import f, g\n\n\ndef test_tool():\n    assert f(1) == 2\n    assert g(2) == 4\n",
}


def _generated(tmp_path, files: dict[str, str]) -> Path:
    root = tmp_path / "project"
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    (tmp_path / "scratch").mkdir()
    return root


def _measure(project: Path, *targets: str):
    return measure(
        MeasureRequest(
            cwd=str(project),
            pytest_args=("-q", "-p", "no:cacheprovider", *(targets or ("tests/unit",))),
            target_files=(str(project / CALC),),
            scratch_dir=str(project.parent / "scratch"),
        )
    )


def _digests(measurement, project: Path) -> dict[str, str]:
    return fresh_digests(measurement, str(project / CALC), (project / CALC).read_text())


def _re_scored(before: dict[str, str], after: dict[str, str]) -> set[str]:
    return {unit for unit in before if before[unit] != after[unit]}


def _edit(project: Path, rel: str) -> None:
    path = project / rel
    path.write_text(path.read_text() + "\n")


@pytest.mark.system
def test_a_tracked_data_file_under_the_collected_test_dir_re_scores_every_unit(tmp_path):
    project = _generated(tmp_path, PROJECT)
    measurement = _measure(project)
    before = _digests(measurement, project)

    _edit(project, "tests/unit/data/rates.json")

    assert _re_scored(before, _digests(measurement, project)) == UNITS


@pytest.mark.system
def test_a_data_file_beside_the_collected_test_dir_re_scores_every_unit(tmp_path):
    project = _generated(tmp_path, {**PROJECT, "tests/data/x.json": '{"x": 1}\n'})
    measurement = _measure(project)
    before = _digests(measurement, project)

    _edit(project, "tests/data/x.json")

    assert _re_scored(before, _digests(measurement, project)) == UNITS


@pytest.mark.system
def test_an_edit_under_a_test_dir_that_is_not_collected_re_scores_nothing(tmp_path):
    project = _generated(tmp_path, PROJECT)
    measurement = _measure(project)
    before = _digests(measurement, project)

    _edit(project, "tests/browser/data/page.json")

    assert _re_scored(before, _digests(measurement, project)) == set()


@pytest.mark.system
def test_a_data_file_beside_uncollected_test_files_re_scores_nothing(tmp_path):
    project = _generated(tmp_path, {**PROJECT, "tests/browser/page.json": '{"page": 2}\n'})
    measurement = _measure(project)
    before = _digests(measurement, project)

    _edit(project, "tests/browser/page.json")

    assert _re_scored(before, _digests(measurement, project)) == set()


@pytest.mark.system
def test_a_git_ignored_file_under_the_collected_test_dir_is_never_an_input(tmp_path):
    project = _generated(tmp_path, PROJECT)
    measurement = _measure(project)
    before = _digests(measurement, project)

    _edit(project, "tests/unit/ignored.json")

    assert _re_scored(before, _digests(measurement, project)) == set()


@pytest.mark.system
def test_a_uv_lock_edit_re_scores_nothing(tmp_path):
    project = _generated(tmp_path, PROJECT)
    measurement = _measure(project)
    before = _digests(measurement, project)

    _edit(project, "uv.lock")

    assert _re_scored(before, _digests(measurement, project)) == set()


@pytest.mark.system
def test_an_edit_to_a_data_file_read_only_in_a_subprocess_re_scores_every_unit(tmp_path):
    project = _generated(tmp_path, {**PROJECT, "tests/unit/test_more.py": SUBPROCESS_READ})
    measurement = _measure(project)
    before = _digests(measurement, project)

    _edit(project, "tests/unit/data/rates.json")

    assert _re_scored(before, _digests(measurement, project)) == UNITS


@pytest.mark.system
def test_a_data_file_in_a_folder_the_run_ignores_re_scores_every_unit(tmp_path):
    project = _generated(
        tmp_path,
        {
            **_TOOL_TESTS,
            "tests/fixtures/cases.txt": "1\n",
            "tests/fixtures/proj/tests/test_x.py": "def test_x():\n    assert True\n",
        },
    )
    measurement = _measure(project, "tests", "--ignore=tests/fixtures")
    before = _digests(measurement, project)
    assert measurement.tests == 1

    _edit(project, "tests/fixtures/cases.txt")

    assert _re_scored(before, _digests(measurement, project)) == UNITS


@pytest.mark.system
def test_a_data_file_in_a_folder_pytest_never_recurses_into_re_scores_every_unit(tmp_path):
    project = _generated(
        tmp_path,
        {**_TOOL_TESTS, "tests/build/test_b.py": "def test_b():\n    assert True\n", "tests/build/data.json": "{}\n"},
    )
    measurement = _measure(project, "tests")
    before = _digests(measurement, project)
    assert measurement.tests == 1

    _edit(project, "tests/build/data.json")

    assert _re_scored(before, _digests(measurement, project)) == UNITS


@pytest.mark.system
def test_a_data_file_in_a_folder_a_conftest_ignores_re_scores_every_unit(tmp_path):
    project = _generated(tmp_path, {**PROJECT, "tests/conftest.py": 'collect_ignore = ["browser"]\n'})
    measurement = _measure(project)
    before = _digests(measurement, project)

    _edit(project, "tests/browser/data/page.json")

    assert _re_scored(before, _digests(measurement, project)) == UNITS


@pytest.mark.system
def test_an_untracked_data_file_under_the_collected_test_dir_re_scores_every_unit(tmp_path):
    project = _generated(tmp_path, PROJECT)
    (project / "tests/unit/data/new.json").write_text('{"new": 1}\n')
    measurement = _measure(project)
    before = _digests(measurement, project)

    _edit(project, "tests/unit/data/new.json")

    assert _re_scored(before, _digests(measurement, project)) == UNITS
