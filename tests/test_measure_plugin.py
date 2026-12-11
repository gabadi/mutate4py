"""Unit tests for the Measurement session's pytest plugin."""

import sys
from types import SimpleNamespace

import pytest

from mutate4py._measure_plugin import MeasurePlugin, _code_files, _explicit_positionals
from mutate4py._measure_record import SessionFacts

pytest_plugins = ["pytester"]


@pytest.fixture(autouse=True)
def _config_loads_no_autoloaded_plugins(monkeypatch):
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")


@pytest.mark.unit
def test_explicit_positionals_are_empty_when_the_ini_testpaths_supplied_the_args(pytester):
    pytester.makeini("[pytest]\ntestpaths = suite\n")
    pytester.mkdir("suite")

    config = pytester.parseconfig()

    assert tuple(config.args) == ("suite",)
    assert _explicit_positionals(config) == ()


@pytest.mark.unit
def test_explicit_positionals_are_the_paths_the_run_was_given(pytester):
    pytester.makeini("[pytest]\ntestpaths = suite\n")
    pytester.mkdir("suite")
    pytester.mkdir("other")

    config = pytester.parseconfig("other")

    assert _explicit_positionals(config) == ("other",)


def _module(monkeypatch, name: str, file: str | None) -> None:
    monkeypatch.setitem(sys.modules, name, SimpleNamespace(__file__=file))


def _class(name: str, module: str, *bases: type) -> type:
    return type(name, bases, {"__module__": module})


def _function(file: str):
    return SimpleNamespace(__code__=compile("pass", file, "exec"))


@pytest.mark.unit
def test_a_tests_code_files_are_its_functions_file_then_the_file_of_each_class_of_its_mro(monkeypatch):
    _module(monkeypatch, "fake_checks", "/proj/tests/box_checks.py")
    _module(monkeypatch, "fake_tests", "/proj/tests/test_box.py")
    base = _class("BoxChecks", "fake_checks")
    item = SimpleNamespace(function=_function("/proj/tests/box_checks.py"), cls=_class("TestBox", "fake_tests", base))

    assert _code_files(item) == (
        "/proj/tests/box_checks.py",
        "/proj/tests/test_box.py",
        "/proj/tests/box_checks.py",
    )


@pytest.mark.unit
def test_a_module_level_test_has_only_its_functions_file():
    item = SimpleNamespace(function=_function("/proj/tests/test_box.py"), cls=None)

    assert _code_files(item) == ("/proj/tests/test_box.py",)


@pytest.mark.unit
def test_a_class_of_a_module_with_no_file_or_no_entry_in_sys_modules_adds_none(monkeypatch):
    _module(monkeypatch, "fake_frozen", None)
    monkeypatch.delitem(sys.modules, "fake_gone", raising=False)
    cls = _class("Mixed", "fake_frozen", _class("Gone", "fake_gone"))

    assert _code_files(SimpleNamespace(function=_function("/proj/tests/test_box.py"), cls=cls)) == (
        "/proj/tests/test_box.py",
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    "item",
    [
        SimpleNamespace(),
        SimpleNamespace(function=None, cls=None),
        SimpleNamespace(function=SimpleNamespace(), cls=None),
    ],
    ids=["no-attributes", "none", "function-without-code"],
)
def test_an_item_with_no_function_code_and_no_class_has_no_code_files(item):
    assert _code_files(item) == ()


@pytest.mark.unit
def test_the_protocol_hands_the_items_code_files_to_the_session_log():
    plugin = MeasurePlugin(None, "record.json", None)
    plugin._switch_context = lambda context: None
    item = SimpleNamespace(
        nodeid="tests/test_a.py::test_x", fixturenames=(), function=_function("/proj/tests/box_checks.py"), cls=None
    )
    hook = plugin.pytest_runtest_protocol(item, None)
    next(hook)
    with pytest.raises(StopIteration):
        hook.send(None)

    facts = SessionFacts(core="ctrace", collected=1, args=(), rootdir="/proj", plugin_files=(), test_files=())
    assert plugin._log.finish(facts).test_code_files == {"tests/test_a.py::test_x": ("/proj/tests/box_checks.py",)}
