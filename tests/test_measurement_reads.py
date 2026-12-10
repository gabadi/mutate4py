"""`measure()` on the `measure_reads` fixture: which data files each unit digests, and what each edit re-scores."""

import shutil
import subprocess
from pathlib import Path

import pytest

from mutate4py._fresh_digests import fresh_digests
from mutate4py._measurement import MeasureRequest, measure

FIXTURE = Path(__file__).parent / "fixtures" / "measure_reads"
CALC, TOOLS = Path("src", "calc.py"), Path("src", "tools.py")
EDITS = [
    ("tests/test_calc.py", {"func/f"}),
    ("tests/data/rates.json", {"func/f"}),
    ("tests/data/shared.json", {"func/g"}),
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

    assert inputs.data_files_for == {
        "tests/test_calc.py": frozenset({"tests/data/rates.json"}),
        "tests/test_more.py": frozenset({"tests/data/shared.json"}),
    }
    assert not {"tests/data/rates.json", "tests/data/shared.json", "tests/data/ignored.json"} & inputs.support_files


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
