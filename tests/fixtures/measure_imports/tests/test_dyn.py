import importlib


def test_dyn():
    assert importlib.import_module("dyn_mod").value() == 4
