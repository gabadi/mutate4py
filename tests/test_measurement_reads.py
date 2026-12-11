"""`measure()` on a git project: a unit's tests digest reads only the test files that reach it."""

import subprocess
from pathlib import Path

import pytest

from mutate4py._fresh_digests import fresh_digests
from mutate4py._measurement import MeasureRequest, measure

CALC = Path("src", "calc.py")
CFG = Path("src", "cfg.py")
ZONE = Path("src", "zone.py")
SOURCES = (CALC, CFG, ZONE)
CFG_UNITS = {"class/Config"}
ZONE_UNITS = {"class/Zone", "func/size"}
PROJECT = {
    "pytest.ini": "[pytest]\npythonpath = src\n",
    ".gitignore": "tests/unit/ignored.json\n",
    "uv.lock": "version = 1\n",
    "src/calc.py": "def f(a):\n    return a + 1\n\n\ndef g(a):\n    return a * 2\n",
    "src/cfg.py": "class Config:\n    LIMIT = 1\n",
    "src/zone.py": "class Zone:\n    SIZE = 1\n\n\ndef size():\n    return Zone.SIZE + 1\n",
    "tests/conftest.py": "import pytest\n",
    "tests/unit/conftest.py": "import pytest\n",
    "tests/unit/helpers.py": "OFFSET = 0\n",
    "tests/unit/test_calc.py": (
        "from calc import f\nfrom helpers import OFFSET\n\n\ndef test_f():\n    assert f(1) == 2 + OFFSET\n"
    ),
    "tests/unit/test_more.py": "from calc import g\n\n\ndef test_g():\n    assert g(2) == 4\n",
    "tests/unit/test_cfg.py": "from cfg import Config\n\n\ndef test_cfg():\n    assert Config.LIMIT == 1\n",
    "tests/unit/test_zone_import.py": "from zone import Zone\n\n\ndef test_zone():\n    assert Zone.SIZE == 1\n",
    "tests/unit/test_zone_call.py": "from zone import size\n\n\ndef test_size():\n    assert size() == 2\n",
    "tests/unit/test_other.py": "def test_other():\n    assert True\n",
    "tests/unit/data/rates.json": '{"rate": 1}\n',
    "tests/unit/ignored.json": '{"local": true}\n',
    "tests/data/x.json": '{"x": 1}\n',
    "tests/browser/test_page.py": "def test_page():\n    assert True\n",
    "tests/browser/data/page.json": '{"page": 1}\n',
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


def _measure(project: Path):
    return measure(
        MeasureRequest(
            cwd=str(project),
            pytest_args=("-q", "-p", "no:cacheprovider", "tests/unit"),
            target_files=tuple(str(project / source) for source in SOURCES),
            scratch_dir=str(project.parent / "scratch"),
        )
    )


def _digests(measurement, project: Path) -> dict[str, str]:
    return {
        unit: digest
        for source in SOURCES
        for unit, digest in fresh_digests(measurement, str(project / source), (project / source).read_text()).items()
    }


def _re_scored(before: dict[str, str], after: dict[str, str]) -> set[str]:
    return {unit for unit in before if before[unit] != after[unit]}


def _edit(project: Path, rel: str, text: str = "\n") -> None:
    path = project / rel
    path.write_text(path.read_text() + text)


@pytest.mark.system
@pytest.mark.parametrize(
    "rel",
    [
        "pytest.ini",
        "tests/conftest.py",
        "tests/unit/conftest.py",
        "tests/unit/helpers.py",
        "tests/unit/data/rates.json",
        "tests/data/x.json",
        "tests/unit/ignored.json",
        "tests/browser/data/page.json",
        "tests/unit/test_other.py",
        "uv.lock",
    ],
)
def test_an_edit_to_a_file_that_is_no_test_file_reaching_a_unit_re_scores_nothing(tmp_path, rel):
    project = _generated(tmp_path, PROJECT)
    measurement = _measure(project)
    before = _digests(measurement, project)

    _edit(project, rel)

    assert _re_scored(before, _digests(measurement, project)) == set()


@pytest.mark.system
def test_a_data_file_that_git_does_not_yet_track_re_scores_nothing(tmp_path):
    project = _generated(tmp_path, PROJECT)
    (project / "tests/unit/data/new.json").write_text('{"new": 1}\n')
    measurement = _measure(project)
    before = _digests(measurement, project)

    _edit(project, "tests/unit/data/new.json")

    assert _re_scored(before, _digests(measurement, project)) == set()


@pytest.mark.system
@pytest.mark.parametrize(
    ("config", "text", "edit"),
    [
        ("pyproject.toml", '[tool.pytest.ini_options]\npythonpath = ["src"]\n', 'addopts = "-q"\n'),
        ("tox.ini", "[pytest]\npythonpath = src\n", "addopts = -q\n"),
        ("setup.cfg", "[tool:pytest]\npythonpath = src\n", "addopts = -q\n"),
        ("pytest.toml", '[pytest]\npythonpath = ["src"]\n', 'addopts = "-q"\n'),
    ],
)
def test_an_edit_to_the_pytest_config_the_run_reads_re_scores_nothing(tmp_path, config, text, edit):
    files = {rel: content for rel, content in PROJECT.items() if rel != "pytest.ini"}
    project = _generated(tmp_path, {**files, config: text})
    measurement = _measure(project)
    before = _digests(measurement, project)

    _edit(project, config, edit)

    assert _re_scored(before, _digests(measurement, project)) == set()


@pytest.mark.system
@pytest.mark.parametrize(
    ("rel", "units"),
    [
        ("tests/unit/test_calc.py", {"func/f"}),
        ("tests/unit/test_more.py", {"func/g"}),
        ("tests/unit/test_cfg.py", CFG_UNITS),
        ("tests/unit/test_zone_call.py", ZONE_UNITS),
        ("tests/unit/test_zone_import.py", {"class/Zone"}),
    ],
)
def test_an_edit_to_a_test_file_re_scores_only_the_units_it_reaches_or_names(tmp_path, rel, units):
    project = _generated(tmp_path, PROJECT)
    measurement = _measure(project)
    before = _digests(measurement, project)

    _edit(project, rel)

    assert _re_scored(before, _digests(measurement, project)) == units
