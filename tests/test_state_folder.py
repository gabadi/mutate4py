"""Unit tests for the `.mutate4py/` state folder helper (#136): every path that writes into the folder ensures its
self-ignoring `.gitignore`, so a normal run never leaves `.mutate4py/` in `git status`.
"""

import os

import pytest

from mutate4py._state_folder import ensure_state_folder, state_folder


def _read(path: str) -> str:
    with open(path) as f:
        return f.read()


@pytest.mark.unit
def test_ensure_creates_the_folder_with_a_self_ignoring_gitignore(tmp_path):
    folder = ensure_state_folder(str(tmp_path))

    assert folder == os.path.join(str(tmp_path), ".mutate4py")
    assert _read(os.path.join(folder, ".gitignore")).strip() == "*"


@pytest.mark.unit
def test_ensure_adds_the_gitignore_to_a_folder_an_earlier_run_left_without_one(tmp_path):
    os.makedirs(tmp_path / ".mutate4py" / "forkserver")

    folder = ensure_state_folder(str(tmp_path))

    assert _read(os.path.join(folder, ".gitignore")).strip() == "*"
    assert os.path.isdir(os.path.join(folder, "forkserver"))


@pytest.mark.unit
def test_ensure_keeps_a_gitignore_that_is_already_there(tmp_path):
    folder = os.path.join(str(tmp_path), ".mutate4py")
    os.makedirs(folder)
    with open(os.path.join(folder, ".gitignore"), "w") as f:
        f.write("*\n!keep.json\n")

    ensure_state_folder(str(tmp_path))

    assert _read(os.path.join(folder, ".gitignore")) == "*\n!keep.json\n"


@pytest.mark.unit
def test_state_folder_names_the_folder_without_creating_it(tmp_path):
    assert state_folder(str(tmp_path)) == os.path.join(str(tmp_path), ".mutate4py")
    assert not os.path.exists(os.path.join(str(tmp_path), ".mutate4py"))
