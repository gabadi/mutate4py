"""Helpers that write a real pytest project into a run's cwd."""

import os

__all__ = [
    "write_always_failing_pytest_project",
    "write_always_passing_pytest_project",
    "write_content_check_pytest_project",
    "write_import_time_lookup_project",
    "write_sleep_if_mutated_pytest_project",
]

_TESTS_DIRNAME = "tests"


def _tests_dir(cwd: str) -> str:
    tests_dir = os.path.join(cwd, _TESTS_DIRNAME)
    os.makedirs(tests_dir, exist_ok=True)
    return tests_dir


def write_always_passing_pytest_project(cwd: str) -> list[str]:
    """Write a trivial always-passing test into cwd/tests; return the pytest_args that select it."""
    with open(os.path.join(_tests_dir(cwd), "test_always_passes.py"), "w") as f:
        f.write("def test_ok():\n    assert True\n")
    return ["-q", "tests"]


def write_always_failing_pytest_project(cwd: str) -> list[str]:
    """Write a trivial always-failing test into cwd/tests; return the pytest_args that select it."""
    with open(os.path.join(_tests_dir(cwd), "test_always_fails.py"), "w") as f:
        f.write("def test_fail():\n    assert False\n")
    return ["-q", "tests"]


def write_content_check_pytest_project(cwd: str, target_path: str, forbidden_text: str) -> list[str]:
    """Write a pytest test that fails iff target_path contains forbidden_text."""
    test_body = (
        "def test_not_mutated():\n"
        f"    with open({target_path!r}) as f:\n"
        "        content = f.read()\n"
        f"    assert {forbidden_text!r} not in content\n"
    )
    with open(os.path.join(_tests_dir(cwd), "test_content_check.py"), "w") as f:
        f.write(test_body)
    return ["-q", "tests"]


def write_sleep_if_mutated_pytest_project(
    cwd: str, target_path: str, mutant_text: str, sleep_seconds: float
) -> list[str]:
    """Write a pytest test that sleeps past a short timeout only when target_path contains mutant_text."""
    test_body = (
        "import time\n\n"
        "def test_maybe_slow():\n"
        f"    with open({target_path!r}) as f:\n"
        "        content = f.read()\n"
        f"    if {mutant_text!r} in content:\n"
        f"        time.sleep({sleep_seconds})\n"
    )
    with open(os.path.join(_tests_dir(cwd), "test_timeout_check.py"), "w") as f:
        f.write(test_body)
    return ["-q", "tests"]


IMPORT_TIME_LOOKUP_SOURCE = 'TABLE = {0: "zero"}\nNAME = TABLE[0]\n\n\ndef double(n):\n    return n * 2\n'
"""Three Sites. The two `0` Sites (lines 1 and 2) make the module raise KeyError when it is imported."""


def write_import_time_lookup_project(cwd: str) -> tuple[str, str]:
    """Write calc.py, a conftest that imports it, and two passing tests into cwd; return (calc.py path, its source)."""
    src_path = os.path.join(cwd, "calc.py")
    with open(src_path, "w") as f:
        f.write(IMPORT_TIME_LOOKUP_SOURCE)
    with open(os.path.join(cwd, "conftest.py"), "w") as f:
        f.write("import calc  # noqa: F401\n")
    test_body = (
        "import calc\n\n\n"
        "def test_name():\n    assert calc.NAME == 'zero'\n\n\n"
        "def test_double():\n    assert calc.double(2) == 4\n"
    )
    with open(os.path.join(_tests_dir(cwd), "test_calc.py"), "w") as f:
        f.write(test_body)
    return src_path, IMPORT_TIME_LOOKUP_SOURCE
