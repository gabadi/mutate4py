"""Unit tests for the pure helpers of the Measurement plugin."""

from types import SimpleNamespace

import pytest

from mutate4py._measure_plugin import _module_paths


@pytest.mark.unit
def test_module_paths_keeps_only_the_modules_with_a_file_path():
    modules = {
        "pkg": SimpleNamespace(__file__="/proj/pkg/__init__.py"),
        "builtin": SimpleNamespace(),
        "namespace": SimpleNamespace(__file__=None),
    }

    assert _module_paths(modules) == {"pkg": "/proj/pkg/__init__.py"}
