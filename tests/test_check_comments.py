"""Unit tests for scripts/check_comments.py, the hard gate that bans code comments and multi-line docstrings."""

import importlib.util
from pathlib import Path
from textwrap import dedent

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("check_comments", REPO_ROOT / "scripts" / "check_comments.py")
check = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(check)

EXPECTED_PROMPT = (
    "Take a look at every code comment and every docstring line listed above.\n"
    "\n"
    "Categorise each comment as:\n"
    "\n"
    "- Tautology: simply repeats what is already visible from the code\n"
    "- Excuse: many comments allow the agent to get away with a hacky implementation, "
    "which then gets propagated through the code\n"
    "- Stale: references code or implementation information that is no longer relevant\n"
    "- Decision Record: documents an important, non-obvious decision about the code\n"
    "\n"
    "For each comment, take this action:\n"
    "\n"
    "- Tautology/Stale: delete the comment\n"
    "- Excuse: delete the comment and fix the hacky implementation in the same change\n"
    "- Decision Record: move it into a test, a name, or one ADR line that states the rejected option\n"
    "\n"
    "A docstring keeps one line that says what the unit does. Delete a docstring that only repeats the name."
)


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text))


def _run(root: Path, capsys, source: str) -> tuple[int, str]:
    _write(root, "src/mod.py", source)
    code = check.main(root)
    return code, capsys.readouterr().out


def _findings(out: str) -> list[str]:
    return out.split("\n\n", 1)[0].splitlines() if out else []


@pytest.mark.unit
def test_a_plain_comment_fails(tmp_path, capsys):
    code, out = _run(tmp_path, capsys, "# explain\nx = 1\n")
    assert code == 1
    assert _findings(out) == ["src/mod.py:1: comment"]


@pytest.mark.unit
def test_a_trailing_comment_fails(tmp_path, capsys):
    code, out = _run(tmp_path, capsys, "x = 1  # explain\n")
    assert code == 1
    assert _findings(out) == ["src/mod.py:1: comment"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "source",
    ["import os  # noqa: F401\n", "x: int = y  # type: ignore\n", "# pragma: no cover\nx = 1\n"],
    ids=["noqa", "type", "pragma"],
)
def test_tool_pragmas_pass(tmp_path, capsys, source):
    assert _run(tmp_path, capsys, source) == (0, "")


@pytest.mark.unit
@pytest.mark.parametrize(
    "comment",
    [
        "# noqa",
        "# noqa: E501",
        "# noqa: E501, F401",
        "# noqa:PLR0913",
        "# type: ignore",
        "# type: ignore[attr-defined]",
        "# type: ignore[attr-defined, misc]",
        "# pragma: no cover",
        "# pragma: no branch",
    ],
)
def test_each_bare_tool_pragma_passes(tmp_path, capsys, comment):
    assert _run(tmp_path, capsys, f"x = 1  {comment}\n") == (0, "")


@pytest.mark.unit
@pytest.mark.parametrize(
    "comment",
    [
        "# pragmatic",
        "# noqa-free",
        "# noqa: E501 - temporary until X",
        "# pragma: no cover - text",
        "# type: ignore[misc] - temporary",
        "# type: this is a hack",
        "# noqa: E402  # type: ignore[attr-defined]",
    ],
)
def test_a_pragma_followed_by_prose_fails(tmp_path, capsys, comment):
    code, out = _run(tmp_path, capsys, f"x = 1  {comment}\n")
    assert code == 1
    assert _findings(out) == ["src/mod.py:1: comment"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "comment",
    [
        "# pragma: keeps the contract",
        "# pragma: keeps",
        "# pragma: no",
        "# pragma: no covers",
        "# pragma: cover",
        "# pragma: no cover no branch",
        "# pragma: nocover",
    ],
)
def test_a_pragma_other_than_no_cover_or_no_branch_fails(tmp_path, capsys, comment):
    code, out = _run(tmp_path, capsys, f"x = 1  {comment}\n")
    assert code == 1
    assert _findings(out) == ["src/mod.py:1: comment"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "comment",
    [
        "# type: list[str]",
        "# type: int | None",
        "# type: Callable[[int], str]",
        "# type: [see, below]",
        "# type: see below",
        "# type: ignore[]",
    ],
)
def test_a_type_comment_other_than_ignore_fails(tmp_path, capsys, comment):
    code, out = _run(tmp_path, capsys, f"x = 1  {comment}\n")
    assert code == 1
    assert _findings(out) == ["src/mod.py:1: comment"]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("source", "findings"),
    [
        (b"import os  # noqa: F401\r\nx = 1\r\n", []),
        (b"x = 1\r\nimport os  # noqa: F401 - temporary\r\n", ["src/mod.py:2: comment"]),
        (b"x = 1\r\n# explain\r\n", ["src/mod.py:2: comment"]),
    ],
    ids=["bare-pragma", "prose-pragma", "plain-comment"],
)
def test_crlf_line_endings_are_checked_like_lf(tmp_path, capsys, source, findings):
    path = tmp_path / "src" / "mod.py"
    path.parent.mkdir(parents=True)
    path.write_bytes(source)
    code = check.main(tmp_path)
    out = capsys.readouterr().out
    assert code == (1 if findings else 0)
    assert _findings(out) == findings


@pytest.mark.unit
def test_a_comment_inside_a_multi_line_expression_fails(tmp_path, capsys):
    code, out = _run(tmp_path, capsys, "x = (\n    1,  # explain\n    2,\n)\n")
    assert code == 1
    assert _findings(out) == ["src/mod.py:2: comment"]


@pytest.mark.unit
def test_a_shebang_on_line_one_passes(tmp_path, capsys):
    assert _run(tmp_path, capsys, "#!/usr/bin/env python\nx = 1\n") == (0, "")


@pytest.mark.unit
def test_a_shebang_below_line_one_fails(tmp_path, capsys):
    code, out = _run(tmp_path, capsys, "x = 1\n#!/usr/bin/env python\n")
    assert code == 1
    assert _findings(out) == ["src/mod.py:2: comment"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "source",
    ["# -*- coding: utf-8 -*-\nx = 1\n", "#!/usr/bin/env python\n# -*- coding: utf-8 -*-\nx = 1\n"],
    ids=["line-one", "line-two"],
)
def test_an_encoding_line_on_line_one_or_two_passes(tmp_path, capsys, source):
    assert _run(tmp_path, capsys, source) == (0, "")


@pytest.mark.unit
def test_an_encoding_line_on_line_three_fails(tmp_path, capsys):
    code, out = _run(tmp_path, capsys, "x = 1\ny = 2\n# -*- coding: utf-8 -*-\n")
    assert code == 1
    assert _findings(out) == ["src/mod.py:3: comment"]


@pytest.mark.unit
def test_a_hash_inside_a_string_is_not_a_comment(tmp_path, capsys):
    assert _run(tmp_path, capsys, 'x = "# not a comment"\n') == (0, "")


@pytest.mark.unit
@pytest.mark.parametrize(
    ("source", "line"),
    [
        ('"""Two\nlines."""\nx = 1\n', 1),
        ('class C:\n    """Two\n    lines."""\n', 2),
        ('def f():\n    """Two\n    lines."""\n', 2),
        ('async def f():\n    """Two\n    lines."""\n', 2),
    ],
    ids=["module", "class", "def", "async-def"],
)
def test_a_multi_line_docstring_fails_for_each_owner(tmp_path, capsys, source, line):
    code, out = _run(tmp_path, capsys, source)
    assert code == 1
    assert _findings(out) == [f"src/mod.py:{line}: docstring"]


@pytest.mark.unit
def test_a_one_line_docstring_passes(tmp_path, capsys):
    assert _run(tmp_path, capsys, 'def f():\n    """Return one."""\n    return 1\n') == (0, "")


@pytest.mark.unit
@pytest.mark.parametrize(
    "source",
    ['x = """\none\ntwo\n"""\n', 'def f():\n    x = 1\n    """\n    not a docstring\n    """\n    return x\n'],
    ids=["assignment", "after-first-statement"],
)
def test_a_multi_line_string_that_is_not_a_docstring_passes(tmp_path, capsys, source):
    assert _run(tmp_path, capsys, source) == (0, "")


@pytest.mark.unit
def test_a_failure_lists_each_finding_then_the_prompt_byte_for_byte(tmp_path, capsys):
    code, out = _run(tmp_path, capsys, '# explain\nx = 1\ndef f():\n    """Two\n    lines."""\n')
    assert code == 1
    assert out == "src/mod.py:1: comment\nsrc/mod.py:4: docstring\n\n" + EXPECTED_PROMPT + "\n"


@pytest.mark.unit
def test_a_clean_tree_exits_zero_with_no_output(tmp_path, capsys):
    _write(tmp_path, "src/a.py", "x = 1\n")
    _write(tmp_path, "tests/test_a.py", "def test_a():\n    assert True\n")
    _write(tmp_path, "acceptance/steps/b.py", "y = 2\n")
    _write(tmp_path, "scripts/c.py", "z = 3\n")
    assert check.main(tmp_path) == 0
    assert capsys.readouterr().out == ""


@pytest.mark.unit
def test_only_the_four_scanned_directories_are_checked(tmp_path, capsys):
    for rel in ("src/a.py", "tests/test_a.py", "acceptance/steps/b.py", "scripts/c.py", "features/d.py", "d.py"):
        _write(tmp_path, rel, "# explain\n")
    assert check.main(tmp_path) == 1
    assert _findings(capsys.readouterr().out) == [
        "acceptance/steps/b.py:1: comment",
        "scripts/c.py:1: comment",
        "src/a.py:1: comment",
        "tests/test_a.py:1: comment",
    ]
