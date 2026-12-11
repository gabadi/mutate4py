"""Unit tests for the Naming tests of a source module (_naming_tests.py), read from real test files."""

import pytest

from mutate4py._naming_tests import _absolute, naming_tests

from ._measurement_helpers import record_for

_CALC = "src/pkg/calc.py"
_TEST = "tests/test_box.py"


def _project(tmp_path, tests: dict[str, str], module_paths: dict[str, str]):
    """Write each test file under tmp_path and return the record that collected them, named by `module_paths`."""
    for rel, text in tests.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    paths = {name: str(tmp_path / rel) for name, rel in module_paths.items()}
    return record_for(rootdir=str(tmp_path), test_files=tuple(str(tmp_path / rel) for rel in tests), module_paths=paths)


def _naming(tmp_path, text: str, source_name: str = "pkg.calc", test_name: str = "tests.test_box") -> frozenset[str]:
    record = _project(tmp_path, {_TEST: text}, {source_name: _CALC, test_name: _TEST})
    return naming_tests(record, [str(tmp_path / _CALC)])[str(tmp_path / _CALC)]


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        "import pkg.calc\n",
        "import os, pkg.calc\n",
        "import pkg.calc as calc\n",
        "from pkg.calc import Box\n",
        "from pkg.calc import Box as B, other\n",
        "from pkg.calc import *\n",
        "from pkg import calc\n",
        "from pkg import other, calc as c\n",
        "def test_size():\n    from pkg.calc import Box\n",
        "class TestBox:\n    def test_size(self):\n        import pkg.calc\n",
    ],
)
def test_a_test_file_that_imports_the_module_by_its_name_names_it(tmp_path, text):
    assert _naming(tmp_path, text) == {_TEST}


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        "import pkg\n",
        "import pkg.other\n",
        "import pkg.calcs\n",
        "import calc\n",
        "from pkg import other\n",
        "from pkg.other import calc\n",
        "from pkg.calculator import Box\n",
        "from pkg.calc.inner import Box\n",
        "from pkgx import calc\n",
        "import os\n\n\ndef test_size():\n    assert True\n",
        "",
    ],
)
def test_a_test_file_that_does_not_import_the_module_by_its_name_does_not_name_it(tmp_path, text):
    assert _naming(tmp_path, text) == frozenset()


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    ["import pkg\n", "from pkg import Box\n", "from pkg import *\n", "from pkg import other\n"],
)
def test_a_package_is_named_by_an_import_of_the_package_itself(tmp_path, text):
    record = _project(tmp_path, {_TEST: text}, {"pkg": "src/pkg/__init__.py", "tests.test_box": _TEST})
    init = str(tmp_path / "src/pkg/__init__.py")

    assert naming_tests(record, [init]) == {init: frozenset({_TEST})}


@pytest.mark.unit
@pytest.mark.parametrize(
    ("text", "test_name", "source_name"),
    [
        ("from ..calc import Box\n", "pkg.tests.test_box", "pkg.calc"),
        ("from .. import calc\n", "pkg.tests.test_box", "pkg.calc"),
        ("from .. import calc as c\n", "pkg.tests.test_box", "pkg.calc"),
        ("def test_size():\n    from ..calc import Box\n", "pkg.tests.test_box", "pkg.calc"),
        ("from ...pkg import calc\n", "top.pkg.tests.test_box", "top.pkg.calc"),
        ("from . import calc\n", "pkg.test_box", "pkg.calc"),
    ],
)
def test_a_relative_import_is_read_from_the_package_of_the_test_module(tmp_path, text, test_name, source_name):
    assert _naming(tmp_path, text, source_name, test_name) == {_TEST}


@pytest.mark.unit
@pytest.mark.parametrize(
    ("text", "test_name"),
    [
        ("from . import calc\n", "pkg.tests.test_box"),
        ("from .calc import Box\n", "pkg.tests.test_box"),
        ("from ... import calc\n", "pkg.tests.test_box"),
        ("from .. import calc\n", "test_box"),
        ("from . import calc\n", "test_box"),
        ("from ..calc import Box\n", "other.tests.test_box"),
    ],
)
def test_a_relative_import_that_does_not_reach_the_module_does_not_name_it(tmp_path, text, test_name):
    assert _naming(tmp_path, text, test_name=test_name) == frozenset()


@pytest.mark.unit
def test_a_relative_import_cannot_be_read_when_the_session_never_loaded_the_test_module_by_a_name(tmp_path):
    record = _project(tmp_path, {_TEST: "from .. import calc\n"}, {"pkg.calc": _CALC})
    source = str(tmp_path / _CALC)

    assert naming_tests(record, [source]) == {source: frozenset()}


@pytest.mark.unit
def test_an_absolute_import_is_read_when_the_session_never_loaded_the_test_module_by_a_name(tmp_path):
    record = _project(tmp_path, {_TEST: "import pkg.calc\n"}, {"pkg.calc": _CALC})
    source = str(tmp_path / _CALC)

    assert naming_tests(record, [source]) == {source: frozenset({_TEST})}


@pytest.mark.unit
def test_a_module_loaded_under_two_names_is_named_by_an_import_of_either(tmp_path):
    record = _project(
        tmp_path,
        {"tests/test_a.py": "import calc\n", "tests/test_b.py": "from src.pkg import calc\n", "tests/test_c.py": ""},
        {"calc": _CALC, "src.pkg.calc": _CALC},
    )
    source = str(tmp_path / _CALC)

    assert naming_tests(record, [source]) == {source: frozenset({"tests/test_a.py", "tests/test_b.py"})}


@pytest.mark.unit
def test_a_test_module_loaded_under_two_names_reads_a_relative_import_from_each(tmp_path):
    record = _project(
        tmp_path,
        {_TEST: "from .. import calc\n"},
        {"pkg.calc": _CALC, "other.tests.test_box": _TEST, "pkg.tests.test_box": _TEST},
    )
    source = str(tmp_path / _CALC)

    assert naming_tests(record, [source]) == {source: frozenset({_TEST})}


@pytest.mark.unit
def test_each_source_gets_its_own_naming_tests_relative_to_rootdir(tmp_path):
    record = _project(
        tmp_path,
        {"tests/sub/test_a.py": "import pkg.calc\n", "tests/test_b.py": "import pkg.other\n"},
        {"pkg.calc": _CALC, "pkg.other": "src/pkg/other.py"},
    )
    calc, other, unknown = (str(tmp_path / rel) for rel in (_CALC, "src/pkg/other.py", "src/pkg/never_loaded.py"))

    assert naming_tests(record, [calc, other, unknown]) == {
        calc: frozenset({"tests/sub/test_a.py"}),
        other: frozenset({"tests/test_b.py"}),
        unknown: frozenset(),
    }


@pytest.mark.unit
def test_only_the_collected_test_files_are_read(tmp_path):
    record = _project(tmp_path, {_TEST: "import pkg.calc\n"}, {"pkg.calc": _CALC})
    (tmp_path / "tests" / "helper.py").write_text("import pkg.calc\n")
    source = str(tmp_path / _CALC)

    assert naming_tests(record, [source]) == {source: frozenset({_TEST})}


@pytest.mark.unit
@pytest.mark.parametrize("text", ["def broken(:\n", "\x00import pkg.calc\n"], ids=["syntax-error", "null-byte"])
def test_a_test_file_that_does_not_parse_names_nothing(tmp_path, text):
    assert _naming(tmp_path, text) == frozenset()


@pytest.mark.unit
def test_a_collected_test_file_that_is_gone_names_nothing(tmp_path):
    record = _project(tmp_path, {_TEST: "import pkg.calc\n"}, {"pkg.calc": _CALC})
    (tmp_path / _TEST).unlink()
    source = str(tmp_path / _CALC)

    assert naming_tests(record, [source]) == {source: frozenset()}


@pytest.mark.unit
@pytest.mark.parametrize(
    ("module", "level", "package", "expected"),
    [
        ("a.b", 0, None, "a.b"),
        ("a.b", 0, "pkg.tests", "a.b"),
        ("x", 1, "pkg.tests", "pkg.tests.x"),
        (None, 1, "pkg.tests", "pkg.tests"),
        ("x", 2, "pkg.tests", "pkg.x"),
        (None, 2, "pkg.tests", "pkg"),
        ("x", 3, "pkg.tests", None),
        (None, 3, "pkg.tests", None),
        ("x", 1, "pkg", "pkg.x"),
        ("x", 2, "pkg", None),
        ("x", 1, "", None),
        ("x", 1, None, None),
    ],
)
def test_a_from_import_is_made_absolute_from_the_package_of_its_test_module(module, level, package, expected):
    assert _absolute(module, level, package) == expected
