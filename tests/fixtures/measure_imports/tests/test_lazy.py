def test_lazy():
    import lazy_mod

    assert lazy_mod.value() == 3
