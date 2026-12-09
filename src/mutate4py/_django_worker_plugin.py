"""pytest plugin loaded per Worker so pytest-django gets a per-Worker test-database identity."""

import os

__all__: list[str] = []


def pytest_configure(config) -> None:
    if hasattr(config, "workerinput"):
        return
    worker_id = os.environ.get("MUTATE4PY_WORKER_ID")
    if worker_id:
        config.workerinput = {"workerid": worker_id}
