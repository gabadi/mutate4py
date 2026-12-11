"""Unit tests for the Naming tests of a source module (_naming_tests.py), read from real test files."""

import dataclasses
import os

import pytest

from mutate4py._naming_tests import _absolute, _package_of, naming_tests

from ._measurement_helpers import record_for

_CALC = "src/pkg/calc.py"
_TEST = "tests/test_box.py"


def _project(tmp_path, tests: dict[str, str], module_paths: dict[str, str], modules: dict[str, str] | None = None):
    """Write each test file and each other module under tmp_path; return the record that collected the test files."""
    for rel, text in {**tests, **(modules or {})}.items():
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
        "from pkg.calc.inner import Box\n",
        "import pkg.calc.inner\n",
        "def test_size():\n    from pkg.calc import Box\n",
        "class TestBox:\n    def test_size(self):\n        import pkg.calc\n",
        "try:\n    import pkg.calc\nexcept ImportError:\n    pass\n",
        "try:\n    pass\nexcept ImportError:\n    import pkg.calc\n",
        "try:\n    pass\nexcept ImportError:\n    pass\nelse:\n    import pkg.calc\n",
        "try:\n    pass\nfinally:\n    import pkg.calc\n",
        "if True:\n    pass\nelse:\n    import pkg.calc\n",
        "with open('x'):\n    import pkg.calc\n",
        "for _ in []:\n    import pkg.calc\n",
        "while False:\n    import pkg.calc\n",
        "match 1:\n    case 1:\n        import pkg.calc\n",
        "async def run():\n    async with a:\n        async for _ in b:\n            import pkg.calc\n",
        "try:\n    pass\nexcept* ImportError:\n    import pkg.calc\n",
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


_INIT = "src/pkg/__init__.py"
_PKG_NAMES = {"pkg": _INIT, "pkg.calc": _CALC, "tests.test_box": _TEST}


def _reached(tmp_path, files: dict[str, str], names: dict[str, str], source: str = _CALC) -> frozenset[str]:
    """The Naming tests of `source` in a project of `files`; a `tests/test_*.py` file is a collected test file."""
    tests = {rel: text for rel, text in files.items() if os.path.basename(rel).startswith("test_")}
    record = _project(tmp_path, tests, names, {rel: text for rel, text in files.items() if rel not in tests})
    return naming_tests(record, [str(tmp_path / source)])[str(tmp_path / source)]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("init", "text"),
    [
        ("from .calc import Box\n", "from pkg import Box\n"),
        ("from . import calc\n", "import pkg\n"),
        ("from .calc import *\n", "from pkg import *\n"),
        ("import pkg.calc\n", "import pkg\n"),
        ("from pkg import calc\n", "import pkg\n"),
        ("from pkg.calc import Box\n", "from pkg import Box\n"),
    ],
)
def test_a_test_file_that_imports_a_package_reaches_the_modules_that_its_init_imports(tmp_path, init, text):
    files = {_INIT: init, _CALC: "class Box:\n    SIZE = 3\n", _TEST: text}

    assert _reached(tmp_path, files, _PKG_NAMES) == {_TEST}


@pytest.mark.unit
def test_a_test_file_that_imports_a_package_whose_init_imports_nothing_does_not_reach_its_modules(tmp_path):
    files = {_INIT: "", _CALC: "SIZE = 3\n", _TEST: "import pkg\n\n\ndef test_pkg():\n    assert pkg\n"}

    assert _reached(tmp_path, files, _PKG_NAMES) == frozenset()


@pytest.mark.unit
def test_a_test_file_reaches_a_module_through_the_init_of_each_package_above_the_module_it_imports(tmp_path):
    files = {
        _INIT: "from .calc import Box\n",
        "src/pkg/sub/__init__.py": "",
        "src/pkg/sub/leaf.py": "LEAF = 1\n",
        _CALC: "class Box:\n    SIZE = 3\n",
        _TEST: "import pkg.sub.leaf\n",
    }
    names = {**_PKG_NAMES, "pkg.sub": "src/pkg/sub/__init__.py", "pkg.sub.leaf": "src/pkg/sub/leaf.py"}

    assert _reached(tmp_path, files, names) == {_TEST}


@pytest.mark.unit
@pytest.mark.parametrize(
    "helpers",
    [
        {"tests/helpers.py": "from pkg.calc import Box\n"},
        {"tests/helpers.py": "def box():\n    from pkg.calc import Box\n\n    return Box\n"},
        {"tests/helpers.py": "from tests import more\n", "tests/more.py": "import pkg.calc\n"},
        {"tests/helpers.py": "from . import more\n", "tests/more.py": "from pkg import calc\n"},
    ],
    ids=["module", "import-in-a-function", "two-modules", "relative-and-two-modules"],
)
def test_a_test_file_reaches_a_module_through_the_modules_it_imports(tmp_path, helpers):
    names = {
        **_PKG_NAMES,
        "tests.helpers": "tests/helpers.py",
        "tests.more": "tests/more.py",
        "tests": "tests/__init__.py",
    }
    files = {_INIT: "", _CALC: "SIZE = 3\n", "tests/__init__.py": "", _TEST: "import tests.helpers\n", **helpers}

    assert _reached(tmp_path, files, names) == {_TEST}


@pytest.mark.unit
def test_modules_that_import_each_other_in_a_cycle_do_not_loop_and_still_reach_the_module(tmp_path):
    files = {
        "src/pkg/a.py": "from pkg import b\n",
        "src/pkg/b.py": "from pkg import a\nfrom pkg import calc\n",
        _INIT: "",
        _CALC: "SIZE = 3\n",
        _TEST: "import pkg.a\n",
    }
    names = {**_PKG_NAMES, "pkg.a": "src/pkg/a.py", "pkg.b": "src/pkg/b.py"}

    assert _reached(tmp_path, files, names) == {_TEST}
    assert _reached(tmp_path, files, names, source="src/pkg/b.py") == {_TEST}


@pytest.mark.unit
def test_a_module_that_no_test_file_imports_directly_or_not_is_reached_by_none(tmp_path):
    files = {
        _INIT: "",
        _CALC: "SIZE = 3\n",
        "src/pkg/orphan.py": "from pkg import calc\n",
        _TEST: "import pkg\n",
    }
    names = {**_PKG_NAMES, "pkg.orphan": "src/pkg/orphan.py"}

    assert _reached(tmp_path, files, names) == frozenset()


@pytest.mark.unit
def test_the_walk_stops_at_a_module_outside_the_project(tmp_path):
    vendor = "lib/site-packages/vendor.py"
    files = {_INIT: "", _CALC: "SIZE = 3\n", vendor: "import pkg.calc\n", _TEST: "import vendor\n"}

    assert _reached(tmp_path, files, {**_PKG_NAMES, "vendor": vendor}) == frozenset()


@pytest.mark.unit
def test_the_walk_stops_at_a_module_that_is_no_python_source(tmp_path):
    extension = "tests/ext.so"
    files = {_INIT: "", _CALC: "SIZE = 3\n", extension: "import pkg.calc\n", _TEST: "import ext\n"}

    assert _reached(tmp_path, files, {**_PKG_NAMES, "ext": extension}) == frozenset()


@pytest.mark.unit
def test_a_module_that_does_not_parse_leads_nowhere(tmp_path):
    files = {_INIT: "", _CALC: "SIZE = 3\n", "tests/helpers.py": "from pkg.calc import (\n", _TEST: "import helpers\n"}

    assert _reached(tmp_path, files, {**_PKG_NAMES, "helpers": "tests/helpers.py"}) == frozenset()


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        'import importlib\n\nimportlib.import_module("pkg.calc")\n',
        'from importlib import import_module\n\nimport_module("pkg.calc")\n',
        '__import__("pkg.calc")\n',
        'def load():\n    return __import__("pkg.calc")\n',
    ],
    ids=["attribute", "function", "builtin", "in-a-function"],
)
def test_an_import_by_a_string_literal_names_the_module(tmp_path, text):
    assert _reached(tmp_path, {_INIT: "", _CALC: "SIZE = 3\n", _TEST: text}, _PKG_NAMES) == {_TEST}


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        'import importlib\n\nname = "pkg.calc"\nimportlib.import_module(name)\n',
        'import importlib\n\nimportlib.import_module("pkg." + "calc")\n',
        "from importlib import import_module\n\nimport_module()\n",
        "from importlib import import_module\n\nimport_module(1)\n",
        'from importlib import import_module\n\nimport_module("pkg.other")\n',
        'print("pkg.calc")\n',
        'registry.register("pkg.calc")\n',
        'handlers["pkg.calc"]("pkg.calc")\n',
    ],
    ids=[
        "computed",
        "concatenated",
        "no-argument",
        "not-a-string",
        "other-module",
        "other-call",
        "method",
        "subscript",
    ],
)
def test_a_call_that_does_not_import_a_literal_module_names_nothing(tmp_path, text):
    assert _reached(tmp_path, {_INIT: "", _CALC: "SIZE = 3\n", _TEST: text}, _PKG_NAMES) == frozenset()


@pytest.mark.unit
@pytest.mark.parametrize(
    ("name", "path", "expected"),
    [
        ("pkg", "src/pkg/__init__.py", "pkg"),
        ("pkg.sub", "src/pkg/sub/__init__.py", "pkg.sub"),
        ("pkg.calc", "src/pkg/calc.py", "pkg"),
        ("pkg.sub.leaf", "src/pkg/sub/leaf.py", "pkg.sub"),
        ("calc", "src/calc.py", None),
        ("conftest", "tests/conftest.py", None),
    ],
)
def test_the_package_of_a_module_is_itself_for_an_init_and_its_parent_for_any_other_module(name, path, expected):
    assert _package_of(name, path) == expected


_FIXTURE = "import pytest\nfrom pkg.calc import Box\n\n\n@pytest.fixture\ndef box_cls():\n    return Box\n"
_CONFTEST_NAMES = {**_PKG_NAMES, "tests.sub.test_box": "tests/sub/test_box.py"}


def _with_conftest(conftest_path: str, text: str = _FIXTURE, test_path: str = _TEST) -> dict[str, str]:
    return {
        _INIT: "",
        _CALC: "SIZE = 3\n",
        conftest_path: text,
        test_path: "def test_size(box_cls):\n    assert box_cls\n",
    }


@pytest.mark.unit
@pytest.mark.parametrize(
    ("conftest_path", "test_path"),
    [
        ("tests/conftest.py", "tests/test_box.py"),
        ("conftest.py", "tests/test_box.py"),
        ("tests/conftest.py", "tests/sub/test_box.py"),
        ("conftest.py", "tests/sub/test_box.py"),
        ("tests/sub/conftest.py", "tests/sub/test_box.py"),
    ],
    ids=["beside", "at-the-rootdir", "in-a-parent-directory", "at-the-rootdir-above-two-directories", "beside-nested"],
)
def test_a_test_file_reaches_a_module_that_a_conftest_of_its_directory_chain_imports(
    tmp_path, conftest_path, test_path
):
    files = _with_conftest(conftest_path, test_path=test_path)

    assert _reached(tmp_path, files, _CONFTEST_NAMES) == {test_path}


@pytest.mark.unit
@pytest.mark.parametrize(
    ("conftest_path", "test_path"),
    [
        ("tests/other/conftest.py", "tests/sub/test_box.py"),
        ("tests/sub/deep/conftest.py", "tests/sub/test_box.py"),
        ("tests/sub/conftest.py", "tests/test_box.py"),
        ("elsewhere/conftest.py", "tests/test_box.py"),
    ],
    ids=["sibling-directory", "directory-below", "child-of-the-test-directory", "unrelated-directory"],
)
def test_a_test_file_does_not_reach_a_module_that_a_conftest_outside_its_directory_chain_imports(
    tmp_path, conftest_path, test_path
):
    files = _with_conftest(conftest_path, test_path=test_path)

    assert _reached(tmp_path, files, _CONFTEST_NAMES) == frozenset()


@pytest.mark.unit
def test_a_conftest_above_the_rootdir_is_not_in_the_directory_chain_of_a_test_file(tmp_path):
    files = {
        "proj/src/pkg/__init__.py": "",
        "proj/src/pkg/calc.py": "SIZE = 3\n",
        "conftest.py": _FIXTURE,
        "proj/tests/test_box.py": "def test_size(box_cls):\n    assert box_cls\n",
    }
    names = {"pkg": "proj/src/pkg/__init__.py", "pkg.calc": "proj/src/pkg/calc.py"}
    tests = {"proj/tests/test_box.py": files["proj/tests/test_box.py"]}
    record = _project(tmp_path, tests, names, {rel: text for rel, text in files.items() if rel not in tests})
    record = dataclasses.replace(record, rootdir=str(tmp_path / "proj"))

    assert naming_tests(record, [str(tmp_path / "proj/src/pkg/calc.py")]) == {
        str(tmp_path / "proj/src/pkg/calc.py"): frozenset()
    }


@pytest.mark.unit
def test_a_conftest_that_imports_no_module_of_the_project_adds_no_reach(tmp_path):
    files = _with_conftest("tests/conftest.py", "import os\n\nimport pytest\n")

    assert _reached(tmp_path, files, _PKG_NAMES) == frozenset()


@pytest.mark.unit
def test_a_conftest_that_does_not_parse_adds_no_reach(tmp_path):
    files = _with_conftest("tests/conftest.py", "from pkg.calc import (\n")

    assert _reached(tmp_path, files, _PKG_NAMES) == frozenset()


@pytest.mark.unit
def test_a_conftest_reaches_a_module_through_the_modules_it_imports(tmp_path):
    files = {
        **_with_conftest("tests/conftest.py", "from helpers import Box\n"),
        "tests/helpers.py": "from pkg.calc import Box\n",
    }

    assert _reached(tmp_path, files, {**_PKG_NAMES, "helpers": "tests/helpers.py"}) == {_TEST}


@pytest.mark.unit
def test_a_conftest_that_was_loaded_as_a_module_of_a_package_reads_its_relative_imports(tmp_path):
    files = {
        **_with_conftest("tests/conftest.py", "from .helpers import Box\n"),
        "tests/__init__.py": "",
        "tests/helpers.py": "from pkg.calc import Box\n",
    }
    names = {**_PKG_NAMES, "tests": "tests/__init__.py", "tests.conftest": "tests/conftest.py"}
    names |= {"tests.helpers": "tests/helpers.py"}

    assert _reached(tmp_path, files, names) == {_TEST}


@pytest.mark.unit
def test_each_conftest_of_the_chain_reaches_for_the_test_files_beneath_it_only(tmp_path):
    files = {
        _INIT: "",
        _CALC: "SIZE = 3\n",
        "src/pkg/other.py": "VALUE = 1\n",
        "tests/conftest.py": "from pkg.calc import Box\n",
        "tests/sub/conftest.py": "from pkg.other import VALUE\n",
        "tests/test_top.py": "def test_top():\n    pass\n",
        "tests/sub/test_low.py": "def test_low():\n    pass\n",
    }
    names = {**_PKG_NAMES, "pkg.other": "src/pkg/other.py"}

    assert _reached(tmp_path, files, names) == {"tests/test_top.py", "tests/sub/test_low.py"}
    assert _reached(tmp_path, files, names, source="src/pkg/other.py") == {"tests/sub/test_low.py"}


_PLUGIN_NAMES = {**_PKG_NAMES, "plugins.box": "plugins/box.py"}


def _with_plugins(conftest: str = "", test: str = "def test_size(box_cls):\n    assert box_cls\n") -> dict[str, str]:
    return {_INIT: "", _CALC: "SIZE = 3\n", "plugins/box.py": _FIXTURE, "tests/conftest.py": conftest, _TEST: test}


@pytest.mark.unit
@pytest.mark.parametrize(
    "plugins",
    [
        'pytest_plugins = "plugins.box"\n',
        'pytest_plugins = ["plugins.box"]\n',
        'pytest_plugins = ("other", "plugins.box")\n',
        'pytest_plugins = {"plugins.box"}\n',
        'pytest_plugins: list[str] = ["plugins.box"]\n',
        'pytest_plugins = ["other"]\npytest_plugins += ["plugins.box"]\n',
        'if True:\n    pytest_plugins = ["plugins.box"]\n',
    ],
    ids=["string", "list", "tuple", "set", "annotated", "augmented", "nested"],
)
@pytest.mark.parametrize("where", ["conftest", "test"])
def test_a_test_file_reaches_a_module_that_a_pytest_plugin_it_loads_imports(tmp_path, plugins, where):
    test = "def test_size(box_cls):\n    assert box_cls\n"
    files = _with_plugins(conftest=plugins) if where == "conftest" else _with_plugins(test=plugins + "\n\n" + test)

    assert _reached(tmp_path, files, _PLUGIN_NAMES) == {_TEST}


@pytest.mark.unit
@pytest.mark.parametrize(
    "plugins",
    [
        'plugin_names = ["plugins.box"]\n',
        'pytest_plugins = ["pytest_cov", "plugins.missing"]\n',
        'pytest_plugins = ["plugins." + "box"]\n',
        "pytest_plugins = [NAME]\n",
        "pytest_plugins = [1, None]\n",
        "pytest_plugins: list[str]\n",
        'registry.pytest_plugins = ["plugins.box"]\n',
        'pytest_plugins["a"] = "plugins.box"\n',
    ],
    ids=["other-name", "outside-the-project", "concatenated", "computed", "no-string", "no-value", "attribute", "item"],
)
def test_a_pytest_plugins_assignment_that_names_no_project_module_by_a_literal_adds_no_reach(tmp_path, plugins):
    assert _reached(tmp_path, _with_plugins(conftest=plugins), _PLUGIN_NAMES) == frozenset()


@pytest.mark.unit
def test_a_plugin_reaches_a_module_through_the_modules_it_imports(tmp_path):
    files = {**_with_plugins(conftest='pytest_plugins = ["plugins.box"]\n'), "plugins/box.py": "import helpers\n"}
    files["tests/helpers.py"] = "from pkg.calc import Box\n"

    assert _reached(tmp_path, files, {**_PLUGIN_NAMES, "helpers": "tests/helpers.py"}) == {_TEST}


@pytest.mark.unit
def test_a_plugin_that_lies_in_a_package_counts_the_init_of_each_package_above_it(tmp_path):
    files = {
        **_with_plugins(conftest='pytest_plugins = ["plugins.sub.box"]\n'),
        "plugins/__init__.py": "import pkg.calc\n",
    }
    names = {**_PLUGIN_NAMES, "plugins": "plugins/__init__.py", "plugins.sub": "plugins/sub/__init__.py"}
    names["plugins.sub.box"] = "plugins/sub/box.py"
    files |= {"plugins/sub/__init__.py": "", "plugins/sub/box.py": ""}

    assert _reached(tmp_path, files, names) == {_TEST}
