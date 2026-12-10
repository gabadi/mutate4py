import json
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def shared_rates():
    return json.loads((Path(__file__).parent / "data" / "shared.json").read_text())
