"""Unit tests for the Measurement session's pytest plugin."""

from types import ModuleType, SimpleNamespace

import pytest

from mutate4py._measure_plugin import _explicit_positionals, _ignore_list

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


def _config(options, plugins=()):
    return SimpleNamespace(
        getoption=lambda name: options.get(name),
        pluginmanager=SimpleNamespace(get_plugins=lambda: list(plugins)),
    )


def _conftest(folder, **attributes):
    module = ModuleType("conftest")
    module.__file__ = f"{folder}/conftest.py"
    module.__dict__.update(attributes)
    return module


@pytest.mark.unit
def test_ignore_list_is_empty_with_no_options_and_no_plugins():
    assert _ignore_list(_config({}), "ignore", "collect_ignore") == ()


@pytest.mark.unit
def test_ignore_list_is_the_option_values_when_no_conftest_ignores_anything():
    config = _config({"ignore_glob": ["/proj/tests/*_slow.py"]}, plugins=[_conftest("/proj/tests")])

    assert _ignore_list(config, "ignore_glob", "collect_ignore_glob") == ("/proj/tests/*_slow.py",)


@pytest.mark.unit
def test_ignore_list_joins_each_conftests_collect_ignore_to_its_folder():
    config = _config(
        {"ignore": ["/proj/tests/unit.py"]},
        plugins=[_conftest("/proj/tests", collect_ignore=["browser"])],
    )

    assert _ignore_list(config, "ignore", "collect_ignore") == ("/proj/tests/unit.py", "/proj/tests/browser")


@pytest.mark.unit
def test_ignore_list_leaves_out_a_plugin_that_is_not_a_conftest():
    helpers = ModuleType("helpers")
    helpers.__file__ = "/proj/tests/helpers.py"
    helpers.collect_ignore = ["browser"]

    assert _ignore_list(_config({}, plugins=[helpers]), "ignore", "collect_ignore") == ()
