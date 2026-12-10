import json
from pathlib import Path

from calc import f

DATA = Path(__file__).parent / "data"


def test_f():
    json.loads((DATA / "rates.json").read_text())
    json.loads((DATA / "ignored.json").read_text())
    assert f(1) == 2
