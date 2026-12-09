"""Fail when a module exceeds one flat cap on physical lines or top-level definitions."""

import ast
from dataclasses import dataclass
from pathlib import Path

_DEF_NODE_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


@dataclass(frozen=True)
class Caps:
    max_lines: int
    max_defs: int


def count_lines(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def count_top_level_defs(path: Path) -> int:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return sum(1 for node in tree.body if isinstance(node, _DEF_NODE_TYPES))


def measure(path: Path) -> tuple[int, int]:
    return count_lines(path), count_top_level_defs(path)


def check_file(rel_path: str, path: Path, caps: Caps) -> str | None:
    """Return a violation message for path, or None if it is clean."""
    lines, defs = measure(path)
    if lines <= caps.max_lines and defs <= caps.max_defs:
        return None
    return f"{rel_path}: lines={lines}, defs={defs} exceeds the cap (lines<={caps.max_lines}, defs<={caps.max_defs})"


def check_files(files: dict[str, Path], caps: Caps) -> list[str]:
    """Check every (rel_path -> path) pair, aggregating all violations."""
    violations = []
    for rel_path, path in files.items():
        violation = check_file(rel_path, path, caps)
        if violation is not None:
            violations.append(violation)
    return violations
