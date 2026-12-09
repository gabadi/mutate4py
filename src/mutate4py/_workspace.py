"""uv workspace autodiscovery for the zero-positional path, read with stdlib tomllib (ADR 0017)."""

import glob
import logging
import os
import sys
import tomllib
from collections.abc import Sequence

_logger = logging.getLogger(__name__)


def _find_pyproject(start: str) -> str | None:
    """Return the nearest pyproject.toml at or above start, or None at the filesystem root."""
    current = os.path.abspath(start)
    while True:
        candidate = os.path.join(current, "pyproject.toml")
        if os.path.isfile(candidate):
            return candidate
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _exit_no_pyproject_found(cwd: str) -> None:
    _logger.error(
        f"error: no [tool.uv.workspace] found; searched from {cwd} upward, no pyproject.toml. Pass a path explicitly."
    )
    sys.exit(2)


def _exit_no_workspace_table(pyproject_path: str) -> None:
    _logger.error(f"error: {pyproject_path} has no [tool.uv.workspace].")
    sys.exit(2)


def _exit_bad_pyproject(path: str, reason: str) -> None:
    _logger.error(f"error: could not read {path}: {reason}")
    sys.exit(2)


def _exit_bad_workspace_key(pyproject_path: str, key: str) -> None:
    _logger.error(f"error: {pyproject_path} [tool.uv.workspace].{key} must be a list of strings.")
    sys.exit(2)


def _load_toml(path: str) -> dict:
    """Parse path as TOML, exiting 2 naming it on any read or parse failure."""
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        _exit_bad_pyproject(path, str(exc))


def _workspace_table(data: dict) -> dict | None:
    return data.get("tool", {}).get("uv", {}).get("workspace")


def _workspace_list(workspace_root: str, workspace: dict, key: str) -> list[str]:
    """The validated list[str] at workspace[key] (default []); exits 2 if it is not a list of strings."""
    value = workspace.get(key, [])
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return value
    pyproject_path = os.path.join(workspace_root, "pyproject.toml")
    _exit_bad_workspace_key(pyproject_path, key)


def _load_workspace_config() -> tuple[str, dict]:
    """Return (workspace_root, workspace_table); exits 2 on any failure."""
    cwd = os.getcwd()
    pyproject_path = _find_pyproject(cwd)
    if pyproject_path is None:
        _exit_no_pyproject_found(cwd)
    data = _load_toml(pyproject_path)
    workspace = _workspace_table(data)
    if workspace is None:
        _exit_no_workspace_table(pyproject_path)
    return os.path.dirname(pyproject_path), workspace


def _resolve_dirs(workspace_root: str, patterns: Sequence[str]) -> list[str]:
    """Directories matched by patterns under workspace_root, ".."-normalized and deduped by realpath."""
    dirs: list[str] = []
    seen_real: set[str] = set()
    for pattern in patterns:
        full_pattern = os.path.normpath(os.path.join(workspace_root, pattern))
        for m in sorted(glob.glob(full_pattern, recursive=True)):
            if not os.path.isdir(m):
                continue
            real = os.path.realpath(m)
            if real in seen_real:
                continue
            seen_real.add(real)
            dirs.append(m)
    return dirs


def _resolve_member_dirs(workspace_root: str, patterns: Sequence[str]) -> list[str]:
    """Glob-matched directories that have their own pyproject.toml; others are skipped silently."""
    dirs = _resolve_dirs(workspace_root, patterns)
    return [d for d in dirs if os.path.isfile(os.path.join(d, "pyproject.toml"))]


def _is_excluded_dir(d: str, excluded: Sequence[str]) -> bool:
    """True if d equals, or sits under, any excluded directory."""
    return any(d == ex or d.startswith(ex + os.sep) for ex in excluded)


def _discover_workspace_roots() -> list[str]:
    """Roots for the zero-positional path: the workspace root, then every kept member directory."""
    workspace_root, workspace = _load_workspace_config()
    exclude_patterns = _workspace_list(workspace_root, workspace, "exclude")
    member_patterns = _workspace_list(workspace_root, workspace, "members")
    excluded = _resolve_dirs(workspace_root, exclude_patterns)
    members = _resolve_member_dirs(workspace_root, member_patterns)
    kept_members = [d for d in members if not _is_excluded_dir(d, excluded)]
    return [workspace_root] + kept_members


def _workspace_exclude_dirs() -> list[str]:
    """Directories to prune from the workspace root's recursive walk."""
    workspace_root, workspace = _load_workspace_config()
    exclude_patterns = _workspace_list(workspace_root, workspace, "exclude")
    return _resolve_dirs(workspace_root, exclude_patterns)
