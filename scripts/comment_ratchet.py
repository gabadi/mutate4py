"""Ratchet the comment and docstring lines of each Python file under src/ and tests/."""

import argparse
import ast
import io
import json
import re
import sys
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAN_DIRS = ("src", "tests")
_UNCOUNTED = re.compile(r"#\s*(type:|noqa|pragma)")
_CODING = re.compile(r"#.*?coding[:=]")
_DOCSTRING_OWNERS = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


def _say(message: str, stream=None) -> None:
    (stream or sys.stdout).write(message + "\n")


def baseline_path(root: Path) -> Path:
    return root / "scripts" / "comment_ratchet_baseline.json"


def _comment_lines(source: bytes) -> set[int]:
    lines = set()
    for tok in tokenize.tokenize(io.BytesIO(source).readline):
        if tok.type != tokenize.COMMENT:
            continue
        line, text = tok.start[0], tok.string
        if line == 1 and text.startswith("#!"):
            continue
        if line <= 2 and _CODING.match(text):
            continue
        if _UNCOUNTED.match(text):
            continue
        lines.add(line)
    return lines


def _docstring_lines(tree: ast.AST) -> set[int]:
    lines = set()
    for node in ast.walk(tree):
        if not isinstance(node, _DOCSTRING_OWNERS) or not node.body:
            continue
        first = node.body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            lines.update(range(first.lineno, (first.end_lineno or first.lineno) + 1))
    return lines


def count_file(path: Path) -> int:
    source = path.read_bytes()
    return len(_comment_lines(source) | _docstring_lines(ast.parse(source)))


def count_tree(root: Path) -> dict[str, int]:
    counts = {}
    for scan in SCAN_DIRS:
        for path in sorted((root / scan).rglob("*.py")):
            counts[path.relative_to(root).as_posix()] = count_file(path)
    return counts


def regressions(current: dict[str, int], baseline: dict[str, int]) -> list[str]:
    problems = []
    for name, count in sorted(current.items()):
        allowed = baseline.get(name, 0)
        if count > allowed:
            label = "new file" if name not in baseline else "raised"
            problems.append(f"{name}: {allowed} -> {count} ({label})")
    return problems


def _lowered(current: dict[str, int], baseline: dict[str, int]) -> dict[str, int]:
    return {name: min(count, baseline[name]) if name in baseline else count for name, count in current.items()}


def _write(path: Path, counts: dict[str, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(sorted(counts.items())), indent=2) + "\n")


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="lower the baseline to the current counts")
    parser.add_argument(
        "--init", action="store_true", help="create the baseline from the current counts, when none exists"
    )
    args = parser.parse_args(argv)

    current = count_tree(root)
    total = sum(current.values())
    path = baseline_path(root)
    if not path.exists():
        if not args.init:
            _say(f"✗ comment ratchet: no baseline at {path}; create one deliberately with --init", sys.stderr)
            return 1
        _write(path, current)
        _say(f"✓ comment ratchet baseline written: {total} lines in {len(current)} files")
        return 0
    if args.init:
        _say(f"✗ comment ratchet: baseline already exists at {path}; lower it with --update", sys.stderr)
        return 1

    baseline = json.loads(path.read_text())
    problems = regressions(current, baseline)
    if problems:
        for problem in problems:
            _say(f"  ✗ {problem}")
        _say("✗ comment ratchet failed: delete the comments; the baseline does not rise")
        return 1
    if args.update:
        _write(path, _lowered(current, baseline))
        _say(f"✓ comment ratchet baseline lowered: {total} lines in {len(current)} files")
        return 0
    below = sum(1 for name, count in current.items() if count < baseline.get(name, 0))
    _say(f"✓ comment ratchet OK: {total} lines in {len(current)} files, {below} below baseline")
    return 0


if __name__ == "__main__":
    sys.exit(main())
