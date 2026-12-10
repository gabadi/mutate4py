"""The tracked or not-ignored git paths the data-file rule filters against; these run real git."""

import subprocess

import pytest

from mutate4py._git_tracked import tracked_files


@pytest.mark.system
def test_tracked_files_are_the_tracked_and_unignored_paths_relative_to_rootdir(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("tests/data/ignored.json\n")
    for rel in ("tests/data/a.json", "tests/data/b.json", "tests/data/ignored.json"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("{}")
    subprocess.run(["git", "-C", str(tmp_path), "add", "tests/data/a.json", ".gitignore"], check=True)

    assert tracked_files(str(tmp_path)) == frozenset({"tests/data/a.json", "tests/data/b.json", ".gitignore"})


@pytest.mark.system
def test_tracked_files_is_none_outside_a_git_repository(tmp_path):
    assert tracked_files(str(tmp_path)) is None


@pytest.mark.unit
def test_tracked_files_is_none_when_git_is_missing(monkeypatch):
    def git_not_installed(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(subprocess, "run", git_not_installed)

    assert tracked_files("/proj") is None


@pytest.mark.unit
def test_tracked_files_drops_the_empty_items_that_follow_each_listed_path(monkeypatch):
    def git_lists_one_file(*args, **kwargs):
        return subprocess.CompletedProcess(args=args, returncode=0, stdout=b"tests/data/a.json\0\0")

    monkeypatch.setattr(subprocess, "run", git_lists_one_file)

    assert tracked_files("/proj") == frozenset({"tests/data/a.json"})


@pytest.mark.unit
def test_tracked_files_is_none_when_git_exits_non_zero_because_rootdir_is_not_a_repository(monkeypatch):
    def git_not_a_repository(*args, **kwargs):
        return subprocess.CompletedProcess(args=args, returncode=128, stdout=b"")

    monkeypatch.setattr(subprocess, "run", git_not_a_repository)

    assert tracked_files("/proj") is None
