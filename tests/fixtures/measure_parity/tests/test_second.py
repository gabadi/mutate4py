import model


def test_clamp_again():
    assert model.clamp(2) == 2


def test_evens():
    assert model.evens([1, 2, 3, 4]) == [2, 4]


def test_countdown():
    assert list(model.countdown(2)) == [2, 1]


def test_pair():
    assert model.Pair(1, "a").right == "a"
