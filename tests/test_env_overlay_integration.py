"""The uv run overlay that the foreign-interpreter guard recommends works in a project with its own .venv."""

import os
import shutil
import subprocess

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FIXTURE_SRC = os.path.join(os.path.dirname(__file__), "fixtures", "plain_project")


def _copy_fixture(tmp_path):
    dest = tmp_path / "plain_project"
    shutil.copytree(FIXTURE_SRC, dest, ignore=shutil.ignore_patterns("__pycache__", ".mutate4py"))
    return str(dest)


@pytest.mark.system
@pytest.mark.parametrize("extra_args", [[], ["--max-workers", "2"]], ids=["serial", "max-workers-2"])
def test_uv_run_with_editable_repo_root_is_accepted_in_project_with_its_own_venv(tmp_path, extra_args):
    project = _copy_fixture(tmp_path)
    command = [
        "uv",
        "run",
        "--with-editable",
        REPO_ROOT,
        "mutate4py",
        "calc.py",
        "--allow-survivors",
        *extra_args,
    ]
    env = {key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"}
    result = subprocess.run(command, cwd=project, capture_output=True, text=True, env=env, timeout=600)
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
