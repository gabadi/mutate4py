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
