"""Unit tests for ImportRecorder: the import edges it records once installed.

The recorder wraps builtins.__import__ and importlib.import_module. Each test
installs it under monkeypatch, which puts both entry points back afterwards."""

import builtins
import importlib
import json

import pytest

from mutate4py._measure_imports import ImportRecorder
from mutate4py._measure_record import ImportEdge


@pytest.fixture
def recorder(monkeypatch):
    monkeypatch.setattr(builtins, "__import__", builtins.__import__)
    monkeypatch.setattr(importlib, "import_module", importlib.import_module)
    installed = ImportRecorder()
    installed.install()
    return installed


def _from_this_file(recorder: ImportRecorder) -> list[ImportEdge]:
    """The edges whose caller is this test module, in first-seen order."""
    return [edge for edge in recorder.edges if edge.importer == __file__]


@pytest.mark.unit
def test_an_import_statement_is_recorded_with_its_caller_and_an_empty_fromlist(recorder):
    import json as imported  # noqa: F401 - the statement under test

    assert ImportEdge(__file__, __package__, "json", 0, (), "import") in recorder.edges
    assert imported is json


@pytest.mark.unit
def test_a_from_import_records_the_names_it_takes(recorder):
    from os import path  # noqa: F401 - the statement under test

    assert ImportEdge(__file__, __package__, "os", 0, ("path",), "import") in recorder.edges


@pytest.mark.unit
def test_a_repeated_call_from_the_same_place_is_recorded_once(recorder):
    for _ in range(3):
        import json  # noqa: F401 - the same statement three times

    assert [edge for edge in _from_this_file(recorder) if edge.name == "json"] == [
        ImportEdge(__file__, __package__, "json", 0, (), "import")
    ]


@pytest.mark.unit
def test_edges_are_listed_in_the_order_they_were_first_seen(recorder):
    import json  # noqa: F401
    import os  # noqa: F401

    assert [edge.name for edge in _from_this_file(recorder)] == ["json", "os"]


@pytest.mark.unit
def test_a_failing_import_is_still_recorded(recorder):
    with pytest.raises(ModuleNotFoundError):
        import no_such_module_for_the_recorder  # noqa: F401

    assert ImportEdge(__file__, __package__, "no_such_module_for_the_recorder", 0, (), "import") in recorder.edges


@pytest.mark.unit
def test_the_recorded_import_returns_what_the_real_one_returns(recorder):
    assert importlib.import_module("json") is json


@pytest.mark.unit
def test_import_module_is_recorded_with_the_package_it_was_given(recorder):
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(".missing", "pkg_for_the_recorder")

    assert ImportEdge(__file__, "pkg_for_the_recorder", ".missing", 0, (), "import_module") in recorder.edges


@pytest.mark.unit
def test_import_module_without_a_package_records_none_for_it(recorder):
    importlib.import_module("json")

    assert ImportEdge(__file__, None, "json", 0, (), "import_module") in recorder.edges


@pytest.mark.unit
def test_a_caller_with_no_file_is_recorded_with_no_importer(recorder):
    exec("import json", {"__builtins__": builtins})

    assert ImportEdge(None, None, "json", 0, (), "import") in recorder.edges
