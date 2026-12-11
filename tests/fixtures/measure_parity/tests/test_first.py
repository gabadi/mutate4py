import pytest

import model


def test_clamp_low():
    assert model.clamp(-1) == 0


def test_clamp_high():
    assert model.clamp(9) == 3


@pytest.mark.parametrize("flag", [True, False])
def test_guarded(flag):
    assert model.guarded(flag=flag) in {"plain", "caught"}


class TestPoint:
    def test_total(self):
        assert model.Point(1, 2).total() == 3
