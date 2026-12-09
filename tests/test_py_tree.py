"""Unit tests for _py_tree.py (shared project-tree walk pruning)."""

from mutate4py._py_tree import walkable_dirs
import pytest


@pytest.mark.unit
def test_walkable_dirs_sorts_and_drops_pycache():
    assert walkable_dirs(["sub", "__pycache__", "abc"]) == ["abc", "sub"]


@pytest.mark.unit
def test_walkable_dirs_prunes_dot_dirs_venv_and_node_modules():
    """Prunes dot dirs, venv and node_modules; build/ and dist/ are deliberately kept."""
    assert walkable_dirs(["sub", ".git", ".venv", "venv", "node_modules", "build", "dist"]) == [
        "build",
        "dist",
        "sub",
    ]
