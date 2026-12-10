"""Unit tests for the Measurement session's pytest plugin."""

import pytest

from mutate4py._measure_plugin import _explicit_positionals

pytest_plugins = ["pytester"]

TEST_CONTEXT = "tests/test_a.py::test_x"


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
