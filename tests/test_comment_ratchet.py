"""Unit tests for scripts/comment_ratchet.py, the gate that keeps comment and docstring counts from rising."""

import importlib.util
import json
from pathlib import Path
from textwrap import dedent

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("comment_ratchet", REPO_ROOT / "scripts" / "comment_ratchet.py")
ratchet = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ratchet)


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text))


def _seed_baseline(root: Path, counts: dict[str, int]) -> None:
    path = ratchet.baseline_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(counts))


def _baseline(root: Path) -> dict[str, int]:
    return json.loads(ratchet.baseline_path(root).read_text())


@pytest.mark.unit
def test_counts_comment_lines_and_every_docstring_line(tmp_path):
    path = tmp_path / "m.py"
    path.write_text(
        dedent('''\
        """Module docstring."""
        # a comment
        x = 1
        def f():
            """Two lines
            of docstring."""
            return x
        ''')
    )
    assert ratchet.count_file(path) == 4


@pytest.mark.unit
def test_shebang_coding_line_and_tool_pragmas_are_not_counted(tmp_path):
    path = tmp_path / "m.py"
    path.write_text(
        "#!/usr/bin/env python\n"
        "# -*- coding: utf-8 -*-\n"
        "# type: ignore\n"
        "import os  # noqa: F401\n"
        "x = 1  # pragma: no cover\n"
        "# explain why\n"
    )
    assert ratchet.count_file(path) == 1


@pytest.mark.unit
def test_only_src_and_tests_are_counted(tmp_path):
    _write(tmp_path, "src/pkg/a.py", "# one\n")
    _write(tmp_path, "tests/test_a.py", "# two\n")
    _write(tmp_path, "acceptance/steps/b.py", "# three\n")
    assert ratchet.count_tree(tmp_path) == {"src/pkg/a.py": 1, "tests/test_a.py": 1}


@pytest.mark.unit
def test_passes_when_counts_fall_and_leaves_the_baseline_alone(tmp_path):
    _write(tmp_path, "src/a.py", "# one\n")
    _seed_baseline(tmp_path, {"src/a.py": 3})
    assert ratchet.main([], root=tmp_path) == 0
    assert _baseline(tmp_path) == {"src/a.py": 3}


@pytest.mark.unit
def test_fails_when_a_files_count_rises(tmp_path, capsys):
    _write(tmp_path, "src/a.py", "# one\n# two\n")
    _seed_baseline(tmp_path, {"src/a.py": 1})
    assert ratchet.main([], root=tmp_path) == 1
    assert "src/a.py: 1 -> 2" in capsys.readouterr().out


@pytest.mark.unit
def test_fails_on_a_new_file_that_has_comments(tmp_path):
    _write(tmp_path, "src/a.py", "x = 1\n")
    _seed_baseline(tmp_path, {"src/a.py": 0})
    _write(tmp_path, "src/new.py", "# explain\n")
    assert ratchet.main([], root=tmp_path) == 1


@pytest.mark.unit
def test_passes_for_a_new_file_with_no_comments(tmp_path):
    _write(tmp_path, "src/new.py", "x = 1\n")
    _seed_baseline(tmp_path, {})
    assert ratchet.main([], root=tmp_path) == 0


@pytest.mark.unit
def test_without_a_baseline_the_gate_fails_and_names_init(tmp_path, capsys):
    _write(tmp_path, "src/a.py", "# one\n")
    assert ratchet.main([], root=tmp_path) == 1
    assert "--init" in capsys.readouterr().err
    assert not ratchet.baseline_path(tmp_path).exists()


@pytest.mark.unit
def test_update_refuses_to_create_a_baseline_from_nothing(tmp_path):
    _write(tmp_path, "src/a.py", "# one\n")
    assert ratchet.main(["--update"], root=tmp_path) == 1
    assert not ratchet.baseline_path(tmp_path).exists()


@pytest.mark.unit
def test_init_writes_the_baseline_from_the_current_counts_once(tmp_path):
    _write(tmp_path, "src/a.py", "# one\n")
    assert ratchet.main(["--init"], root=tmp_path) == 0
    assert _baseline(tmp_path) == {"src/a.py": 1}
    assert ratchet.main([], root=tmp_path) == 0


@pytest.mark.unit
def test_init_refuses_to_overwrite_an_existing_baseline_even_to_raise_it(tmp_path):
    _write(tmp_path, "src/a.py", "# one\n")
    _seed_baseline(tmp_path, {"src/a.py": 0})
    assert ratchet.main(["--init"], root=tmp_path) == 1
    assert _baseline(tmp_path) == {"src/a.py": 0}


@pytest.mark.unit
def test_update_lowers_the_baseline_and_drops_removed_files(tmp_path):
    _write(tmp_path, "src/a.py", "# one\n")
    _seed_baseline(tmp_path, {"src/a.py": 4, "src/gone.py": 2})
    assert ratchet.main(["--update"], root=tmp_path) == 0
    assert _baseline(tmp_path) == {"src/a.py": 1}


@pytest.mark.unit
def test_update_never_raises_the_baseline(tmp_path):
    _write(tmp_path, "src/a.py", "# one\n# two\n")
    _seed_baseline(tmp_path, {"src/a.py": 1})
    assert ratchet.main(["--update"], root=tmp_path) == 1
    assert _baseline(tmp_path) == {"src/a.py": 1}
