"""Unit tests for the Measurement session's pytest plugin."""

from types import SimpleNamespace

import pytest

from mutate4py._measure_plugin import _explicit_positionals, _read_context
from mutate4py._measure_record import EMPTY_CONTEXT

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


@pytest.mark.unit
@pytest.mark.parametrize("scope", ["session", "package", "module", "class"])
def test_a_fixture_set_up_outside_function_scope_is_credited_to_every_unit(scope):
    fixturedef = SimpleNamespace(argname="rates", scope=scope)

    assert _read_context(fixturedef, TEST_CONTEXT) == EMPTY_CONTEXT


@pytest.mark.unit
def test_a_function_scoped_fixture_setup_is_credited_to_the_test_that_ran_it():
    fixturedef = SimpleNamespace(argname="tmp_thing", scope="function")

    assert _read_context(fixturedef, TEST_CONTEXT) == TEST_CONTEXT
