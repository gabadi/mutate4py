from tools import g


def test_g(shared_rates):
    assert g(2) == 1 and shared_rates == {"shared": 1}
