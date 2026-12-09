"""The Importing tests of a real Measurement session (#138).

The fixture project reaches each of its four sources by one import shape the
recorder sees: a conftest import, a second test importing the same module
(a cached import, still a call), a lazy import in a test body, and an
`importlib.import_module` call. One session per test (about a second), so these
are system tests: the recorder runs in the spawned interpreter.
"""

import os
import shutil
from pathlib import Path

import pytest

from mutate4py._measurement import MeasureRequest, Measurement, Static, measure

FIXTURE = Path(__file__).parent / "fixtures" / "measure_imports"
SOURCES = ("conf_dep.py", "shared.py", "lazy_mod.py", "dyn_mod.py")


def _measure_fixture(tmp_path: Path) -> tuple[Path, Measurement]:
    root = tmp_path / "project"
    shutil.copytree(FIXTURE, root)
    (tmp_path / "scratch").mkdir()
    measurement = measure(
        MeasureRequest(
            cwd=str(root),
            pytest_args=("-q", "-p", "no:cacheprovider"),
            target_files=tuple(str(root / source) for source in SOURCES),
            scratch_dir=str(tmp_path / "scratch"),
        )
    )
    return root, measurement


FIXTURE_NAMES = frozenset({"conf_dep", "shared", "lazy_mod", "dyn_mod", "importlib"})


def _fixture_edges(m: Measurement, root: Path) -> set[tuple[str, str, str]]:
    """(importer, name, via) for the calls the fixture makes, from files under the project.

    pytest's own imports from the test files (assertion rewriting, builtins) are
    recorded too; they are not the fixture's, so only its own module names are kept.
    """
    base = os.path.realpath(root)
    edges = set()
    for edge in m.imports:
        if edge.importer is None or edge.name not in FIXTURE_NAMES:
            continue
        importer = os.path.realpath(edge.importer)
        if importer.startswith(base + os.sep):
            edges.add((os.path.relpath(importer, base), edge.name, edge.via))
    return edges


@pytest.mark.system
def test_the_record_holds_one_edge_per_import_call_the_fixture_makes(tmp_path):
    root, m = _measure_fixture(tmp_path)

    assert _fixture_edges(m, root) == {
        ("tests/conftest.py", "conf_dep", "import"),
        ("tests/test_a.py", "shared", "import"),
        ("tests/test_b.py", "shared", "import"),
        ("tests/test_dyn.py", "importlib", "import"),
        ("tests/test_dyn.py", "dyn_mod", "import_module"),
        ("tests/test_lazy.py", "lazy_mod", "import"),
    }


@pytest.mark.system
def test_each_import_shape_gives_its_source_the_test_files_that_reach_it(tmp_path):
    root, m = _measure_fixture(tmp_path)
    importing = m.digest_inputs().importing

    def canonical(source: str) -> str:
        return os.path.realpath(root / source)

    # Imported by tests/conftest.py at collection: every test file under tests/.
    assert importing[canonical("conf_dep.py")] == frozenset(
        {"tests/test_a.py", "tests/test_b.py", "tests/test_lazy.py", "tests/test_dyn.py", "tests/sub/test_deep.py"}
    )
    # Imported by two test files; the second import is served from sys.modules.
    assert importing[canonical("shared.py")] == frozenset({"tests/test_a.py", "tests/test_b.py"})
    # Imported by a statement in one test body.
    assert importing[canonical("lazy_mod.py")] == frozenset({"tests/test_lazy.py"})
    # Imported by importlib.import_module in one test.
    assert importing[canonical("dyn_mod.py")] == frozenset({"tests/test_dyn.py"})


@pytest.mark.system
def test_an_import_time_line_is_static_with_the_importing_test_files(tmp_path):
    root, m = _measure_fixture(tmp_path)

    assert m.outcome(str(root / "shared.py"), 1) == Static(frozenset({"tests/test_a.py", "tests/test_b.py"}))
