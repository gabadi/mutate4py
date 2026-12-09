"""System tests for per-Worker Django test databases, run through the real CLI."""

import os
import shutil
import subprocess
import sys

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FIXTURE_SRC = os.path.join(os.path.dirname(__file__), "fixtures", "django_project")


@pytest.fixture(autouse=True)
def _nested_pytest_loads_pytest_django(monkeypatch):
    existing = os.environ.get("PYTEST_ADDOPTS", "")
    monkeypatch.setenv("PYTEST_ADDOPTS", f"{existing} -p pytest_django.plugin".strip())


def _copy_fixture(tmp_path):
    dest = tmp_path / "django_project"
    shutil.copytree(FIXTURE_SRC, dest, ignore=shutil.ignore_patterns("__pycache__", "*.sqlite3*", ".mutate4py"))
    return str(dest)


def _run_cli(cwd: str, extra_args: list[str], *, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": os.path.join(REPO_ROOT, "src")}
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-m", "mutate4py", *extra_args],
        cwd=cwd,
        capture_output=True,
        text=True,
        env=env,
        timeout=180,
    )


@pytest.mark.system
def test_two_workers_get_distinct_test_databases_with_reuse_db(tmp_path):
    project = _copy_fixture(tmp_path)
    shared_db_dir = tmp_path / "shared_db"
    shared_db_dir.mkdir()

    result = _run_cli(
        project,
        ["calc.py", "--pytest-args=-q --reuse-db", "--max-workers", "2"],
        extra_env={"MUTATE4PY_FIXTURE_DB_DIR": str(shared_db_dir)},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Killed: 2" in result.stdout
    assert "Survived: 0" in result.stdout

    db_files = sorted(shared_db_dir.glob("test_db.sqlite3_*"))
    assert [p.name for p in db_files] == ["test_db.sqlite3_gw1", "test_db.sqlite3_gw2"], (
        "expected one distinct, suffixed test database per Worker, created by the one "
        "DB-using test that covers calc.py's lines; a shared "
        f"unsuffixed test_db.sqlite3 (the pre-fix collision target) is a "
        f"separate, expected baseline-run artifact, not one of these: {db_files}"
    )


_PYTEST_ARGS_NO_TACH = "--pytest-args=-p no:tach -q"


@pytest.mark.system
def test_app_loaded_module_swaps_its_method_body_and_runs_its_class_body_site_in_a_fresh_interpreter(tmp_path):
    project = _copy_fixture(tmp_path)
    result = _run_cli(project, ["polls/models.py", "--allow-survivors", _PYTEST_ARGS_NO_TACH])
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Executor: forking (fresh import 0, swap 1, fresh interpreter 1)" in result.stdout, (
        "polls/models.py is imported by django.setup() during priming: the is_popular body is swapped,"
        " the class-body default runs in a fresh interpreter"
    )
    assert "Killed: 1" in result.stdout
    assert "Survived: 1" in result.stdout


@pytest.mark.system
def test_non_app_loaded_module_keeps_warm_path(tmp_path):
    project = _copy_fixture(tmp_path)
    result = _run_cli(project, ["calc.py", _PYTEST_ARGS_NO_TACH])
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Executor: forking (fresh import 2, swap 0, fresh interpreter 0)" in result.stdout, (
        "calc.py is never imported by django.setup(), so each child imports it fresh"
    )
    assert "Killed: 2" in result.stdout
    assert "Survived: 0" in result.stdout


_PROBE_SCRIPT = """
import os
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings")
import sys
sys.path.insert(0, os.getcwd())

from mutate4py._forking_executor import ForkingExecutor

# django.setup() (which the collect-only prime triggers) imports every
# INSTALLED_APPS model module whichever file is guarded; tach, installed in
# this environment, is fork-unsafe, so the prime blocks it.
target = os.path.join(os.getcwd(), "calc.py")
executor = ForkingExecutor(cwd=os.getcwd(), guarded_path=target, prime_args=["-p", "no:tach"])
executor.prime()

import django  # noqa: E402
from django.db import connections  # noqa: E402

conn = connections["default"]
assert conn.connection is None, "priming must never open a live db connection"
print("PRIME_HELD_NO_DB_CONNECTION")
"""


@pytest.mark.system
def test_primed_parent_never_holds_live_db_connection(tmp_path):
    """Drives ForkingExecutor.prime() in a real subprocess; the primed parent opens no DB connection."""
    project = _copy_fixture(tmp_path)
    result = subprocess.run(
        [sys.executable, "-c", _PROBE_SCRIPT],
        cwd=project,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": os.path.join(REPO_ROOT, "src")},
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PRIME_HELD_NO_DB_CONNECTION" in result.stdout
