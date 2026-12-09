"""Fail on every code comment and every multi-line docstring in the scanned Python files."""

import ast
import io
import re
import sys
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAN_DIRS = ("src", "tests", "acceptance", "scripts")
_NOQA = re.compile(r"#\s*noqa(?::\s*[A-Z]+[0-9]*(?:\s*,\s*[A-Z]+[0-9]*)*)?")
_TYPE_IGNORE = re.compile(r"#\s*type:\s*ignore(?:\[[\w\s,-]*\])?")
_TYPE = re.compile(r"#\s*type:\s*(.+)")
_PRAGMA = re.compile(r"#\s*pragma:\s*[a-z]+(?:\s+[a-z]+)*")
_TYPE_NODES = (
    ast.Expression,
    ast.Name,
    ast.Attribute,
    ast.Subscript,
    ast.Tuple,
    ast.List,
    ast.Constant,
    ast.BinOp,
    ast.BitOr,
    ast.Load,
)
_CODING = re.compile(r"#.*?coding[:=]")
_DOCSTRING_OWNERS = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
PROMPT = (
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


def _is_type_expression(text: str) -> bool:
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return False
    return all(isinstance(node, _TYPE_NODES) for node in ast.walk(tree))


def _is_bare_pragma(comment: str) -> bool:
    text = comment.rstrip()
    if _NOQA.fullmatch(text) or _TYPE_IGNORE.fullmatch(text) or _PRAGMA.fullmatch(text):
        return True
    match = _TYPE.fullmatch(text)
    return match is not None and _is_type_expression(match.group(1))


def _comment_findings(source: bytes) -> list[tuple[int, str]]:
    findings = []
    for tok in tokenize.tokenize(io.BytesIO(source).readline):
        if tok.type != tokenize.COMMENT:
            continue
        line, text = tok.start[0], tok.string
        if line == 1 and text.startswith("#!"):
            continue
        if line <= 2 and _CODING.match(text):
            continue
        if _is_bare_pragma(text):
            continue
        findings.append((line, "comment"))
    return findings


def _docstring_findings(tree: ast.AST) -> list[tuple[int, str]]:
    findings = []
    for node in ast.walk(tree):
        if not isinstance(node, _DOCSTRING_OWNERS) or not node.body:
            continue
        first = node.body[0]
        if not (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)):
            continue
        if isinstance(first.value.value, str) and (first.end_lineno or first.lineno) > first.lineno:
            findings.append((first.lineno, "docstring"))
    return findings


def scan_file(path: Path, root: Path) -> list[str]:
    rel = path.relative_to(root).as_posix()
    source = path.read_bytes()
    found = _comment_findings(source) + _docstring_findings(ast.parse(source))
    return [f"{rel}:{line}: {kind}" for line, kind in sorted(found)]


def _scanned_files(root: Path) -> list[Path]:
    return sorted(path for scan in SCAN_DIRS for path in (root / scan).rglob("*.py"))


def main(root: Path = ROOT) -> int:
    lines = [line for path in _scanned_files(root) for line in scan_file(path, root)]
    if not lines:
        return 0
    sys.stdout.write("\n".join(lines) + "\n\n" + PROMPT + "\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
