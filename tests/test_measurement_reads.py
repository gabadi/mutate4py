"""`measure()` on the `measure_reads` fixture: which data files each unit digests, and what each edit re-scores."""

import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

from mutate4py._fresh_digests import fresh_digests
from mutate4py._measurement import MeasureRequest, measure

FIXTURE = Path(__file__).parent / "fixtures" / "measure_reads"
CALC, TOOLS = Path("src", "calc.py"), Path("src", "tools.py")
EDITS = [
    ("tests/test_calc.py", {"func/f"}),
    ("tests/data/rates.json", {"func/f"}),
    ("tests/data/shared.json", {"func/f", "func/g"}),
    ("tests/data/ignored.json", set()),
]


@pytest.fixture
def project(tmp_path) -> Path:
    root = tmp_path / "project"
    shutil.copytree(FIXTURE, root)
    (root / ".gitignore").write_text("tests/data/ignored.json\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    (tmp_path / "scratch").mkdir()
    return root


def _measure(project: Path):
    return measure(
        MeasureRequest(
            cwd=str(project),
            pytest_args=("-q", "-p", "no:cacheprovider"),
            target_files=(str(project / CALC), str(project / TOOLS)),
            scratch_dir=str(project.parent / "scratch"),
        )
    )


def _digests(measurement, project: Path) -> dict[str, str]:
    """The digest of every function in both measured files, keyed by function id."""
    return {
        **fresh_digests(measurement, str(project / CALC), (project / CALC).read_text()),
        **fresh_digests(measurement, str(project / TOOLS), (project / TOOLS).read_text()),
    }


@pytest.mark.system
def test_each_unit_digests_only_the_git_tracked_data_files_its_tests_read(project):
    inputs = _measure(project).digest_inputs()

    assert inputs.data_files_for == {"tests/test_calc.py": frozenset({"tests/data/rates.json"})}
    assert "tests/data/shared.json" in inputs.support_files
    assert "tests/data/rates.json" not in inputs.support_files
    assert "tests/data/ignored.json" not in inputs.support_files


@pytest.mark.system
def test_each_edit_re_scores_only_the_units_whose_reaching_tests_read_it(project):
    measurement = _measure(project)
    previous = _digests(measurement, project)
    for rel, expected in EDITS:
        path = project / rel
        path.write_text(path.read_text() + "\n")
        current = _digests(measurement, project)

        assert {unit for unit in previous if previous[unit] != current[unit]} == expected, rel
        previous = current


COLLECTION_PROJECT = {
    "pytest.ini": "[pytest]\npythonpath = src\n",
    "src/calc.py": "def f(a):\n    return a + 1\n\n\ndef g(a):\n    return a * 2\n",
    "tests/data/rates.json": '{"rate": 1}\n',
    "tests/test_calc.py": textwrap.dedent(
        """\
        import json
        from pathlib import Path

        from calc import f

        RATES = json.loads((Path(__file__).parent / "data" / "rates.json").read_text())


        def test_f():
            assert f(1) == 2
        """
    ),
    "tests/test_more.py": "from calc import g\n\n\ndef test_g():\n    assert g(2) == 4\n",
}

FIXTURE_PROJECT = {
    "pytest.ini": "[pytest]\npythonpath = src\n",
    "src/calc.py": "def f(a):\n    return a + 1\n\n\ndef g(a):\n    return a * 2\n",
    "tests/data/rates.json": '{"rate": 1}\n',
    "tests/conftest.py": textwrap.dedent(
        """\
        import json
        from pathlib import Path

        import pytest


        @pytest.fixture(scope="session")
        def rates():
            return json.loads((Path(__file__).parent / "data" / "rates.json").read_text())
        """
    ),
    "tests/test_calc.py": textwrap.dedent(
        """\
        from calc import f


        def test_f(request):
            rates = request.getfixturevalue("rates")
            assert f(rates["rate"]) == 2
        """
    ),
    "tests/test_more.py": textwrap.dedent(
        """\
        from calc import g


        def test_g(request):
            rates = request.getfixturevalue("rates")
            assert g(rates["rate"]) == 2
        """
    ),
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


def _measure_src(project: Path):
    return measure(
        MeasureRequest(
            cwd=str(project),
            pytest_args=("-q", "-p", "no:cacheprovider"),
            target_files=(str(project / CALC),),
            scratch_dir=str(project.parent / "scratch"),
        )
    )


@pytest.mark.system
def test_a_data_file_read_while_a_test_module_is_collected_is_support_for_every_unit(tmp_path):
    project = _generated(tmp_path, COLLECTION_PROJECT)

    inputs = _measure_src(project).digest_inputs()

    assert "tests/data/rates.json" in inputs.support_files
    assert all("tests/data/rates.json" not in files for files in inputs.data_files_for.values())


@pytest.mark.system
def test_an_edit_to_a_data_file_read_at_collection_re_scores_every_unit(tmp_path):
    project = _generated(tmp_path, COLLECTION_PROJECT)
    measurement = _measure_src(project)
    before = fresh_digests(measurement, str(project / CALC), (project / CALC).read_text())
    (project / "tests/data/rates.json").write_text('{"rate": 2}\n')
    after = fresh_digests(measurement, str(project / CALC), (project / CALC).read_text())

    assert {unit for unit in before if before[unit] != after[unit]} == {"func/f", "func/g"}


@pytest.mark.system
def test_a_session_fixture_read_through_getfixturevalue_is_support_for_every_unit(tmp_path):
    project = _generated(tmp_path, FIXTURE_PROJECT)

    inputs = _measure_src(project).digest_inputs()

    assert "tests/data/rates.json" in inputs.support_files
    assert all("tests/data/rates.json" not in files for files in inputs.data_files_for.values())


@pytest.mark.system
def test_an_edit_to_a_session_fixture_data_file_set_up_by_getfixturevalue_re_scores_every_unit(tmp_path):
    project = _generated(tmp_path, FIXTURE_PROJECT)
    measurement = _measure_src(project)
    before = fresh_digests(measurement, str(project / CALC), (project / CALC).read_text())
    (project / "tests/data/rates.json").write_text('{"rate": 2}\n')
    after = fresh_digests(measurement, str(project / CALC), (project / CALC).read_text())

    assert {unit for unit in before if before[unit] != after[unit]} == {"func/f", "func/g"}


RELATIVE_PROJECT = {
    "pytest.ini": "[pytest]\npythonpath = src\n",
    "src/calc.py": "def f(a):\n    return a + 1\n\n\ndef g(a):\n    return a * 2\n",
    "tests/data/rates.json": '{"rate": 1}\n',
    "tests/test_relative.py": textwrap.dedent(
        """\
        import json
        from pathlib import Path

        from calc import f


        def test_f(monkeypatch):
            monkeypatch.chdir(Path(__file__).parent / "data")
            with open("rates.json") as handle:
                rate = json.load(handle)["rate"]
            assert f(rate) == 2
        """
    ),
}


@pytest.mark.system
def test_a_read_by_a_relative_path_after_a_chdir_is_credited_to_the_file_it_named(tmp_path):
    project = _generated(tmp_path, RELATIVE_PROJECT)

    inputs = _measure_src(project).digest_inputs()

    assert inputs.data_files_for == {"tests/test_relative.py": frozenset({"tests/data/rates.json"})}


@pytest.mark.system
def test_an_edit_to_a_file_read_by_a_relative_path_after_a_chdir_re_scores_the_unit_that_read_it(tmp_path):
    project = _generated(tmp_path, RELATIVE_PROJECT)
    measurement = _measure_src(project)
    before = fresh_digests(measurement, str(project / CALC), (project / CALC).read_text())
    (project / "tests/data/rates.json").write_text('{"rate": 2}\n')
    after = fresh_digests(measurement, str(project / CALC), (project / CALC).read_text())

    assert {unit for unit in before if before[unit] != after[unit]} == {"func/f"}
