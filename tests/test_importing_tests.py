"""Unit tests for the Importing tests derivation: the cases the import-shape tests in
test_measurement_index.py do not reach."""

import pytest

from mutate4py._importing_tests import ALL, importing_tests
from mutate4py._measure_record import ImportEdge, MeasureRecord

PKG_MOD = "/proj/pkg/mod.py"
TEST_A = "/proj/tests/test_a.py"


def _record(**overrides) -> MeasureRecord:
    fields = {
        "core": "ctrace",
        "collected": 1,
        "args": ("tests",),
        "rootdir": "/proj",
        "inipath": None,
        "tests": {},
        "requested": {},
        "fixture_setups": (),
        "failed": (),
        "test_files": (TEST_A,),
        "conftests": (),
        "support_modules": (),
    }
    fields.update(overrides)
    return MeasureRecord(**fields)


@pytest.mark.unit
def test_all_tests_reprs_as_the_bare_word():
    assert repr(ALL) == "ALL"


@pytest.mark.unit
def test_a_relative_import_with_no_package_names_no_module_so_the_source_is_importing_for_all():
    record = _record(
        imports=(ImportEdge(importer=TEST_A, package=None, name="mod", level=1, fromlist=(), via="import"),),
        module_paths={"pkg.mod": PKG_MOD},
    )

    assert importing_tests(record, [PKG_MOD])[PKG_MOD] is ALL


TEST_BASE = "/proj/tests/test_base.py"
TEST_SUB = "/proj/tests/test_sub.py"
TEST_OUT = "/proj/tests/test_out.py"
CONFTEST = "/proj/tests/sub/conftest.py"
TEST_IN = "/proj/tests/sub/test_in.py"
PYTEST_ROOT = "/venv/pytest/__init__.py"
PYTEST_PYTHON = "/venv/_pytest/python.py"
PYTEST_PATHLIB = "/venv/_pytest/pathlib.py"


def _import(importer, name, *, via="import", fromlist=()):
    return ImportEdge(importer=importer, package=None, name=name, level=0, fromlist=tuple(fromlist), via=via)


@pytest.mark.unit
def test_a_test_file_that_imports_a_test_file_that_imports_the_source_is_importing_for_both():
    record = _record(
        test_files=(TEST_BASE, TEST_SUB),
        imports=(_import(TEST_BASE, "pkg.mod"), _import(TEST_SUB, "tests.test_base")),
        module_paths={"tests.test_base": TEST_BASE, "pkg.mod": PKG_MOD},
    )

    assert importing_tests(record, [PKG_MOD])[PKG_MOD] == frozenset({"tests/test_base.py", "tests/test_sub.py"})


@pytest.mark.unit
def test_a_conftest_imported_from_outside_its_directory_is_importing_for_the_test_file_that_imports_it_too():
    record = _record(
        test_files=(TEST_OUT, TEST_IN),
        conftests=(CONFTEST,),
        imports=(_import(CONFTEST, "pkg.mod"), _import(TEST_OUT, "tests.sub.conftest", fromlist=("fixture_x",))),
        module_paths={"tests.sub.conftest": CONFTEST, "pkg.mod": PKG_MOD},
    )

    assert importing_tests(record, [PKG_MOD])[PKG_MOD] == frozenset({"tests/test_out.py", "tests/sub/test_in.py"})


@pytest.mark.unit
def test_a_bare_import_of_a_package_names_every_module_under_it_so_a_later_attribute_access_is_covered():
    record = _record(
        imports=(_import(TEST_A, "pkg"),),
        module_paths={"pkg": "/proj/pkg/__init__.py", "pkg.mod": PKG_MOD},
    )

    assert importing_tests(record, [PKG_MOD])[PKG_MOD] == frozenset({"tests/test_a.py"})


@pytest.mark.unit
def test_a_test_file_pytest_imports_through_its_own_chain_does_not_make_the_source_importing_for_all():
    record = _record(
        imports=(
            _import(None, "pytest"),
            _import(PYTEST_ROOT, "_pytest.python"),
            _import(PYTEST_PYTHON, "_pytest.pathlib"),
            _import(PYTEST_PATHLIB, "tests.test_a", via="import_module"),
            _import(TEST_A, "pkg.mod"),
        ),
        module_paths={
            "pytest": PYTEST_ROOT,
            "_pytest.python": PYTEST_PYTHON,
            "_pytest.pathlib": PYTEST_PATHLIB,
            "tests.test_a": TEST_A,
            "pkg.mod": PKG_MOD,
        },
    )

    assert importing_tests(record, [PKG_MOD])[PKG_MOD] == frozenset({"tests/test_a.py"})
