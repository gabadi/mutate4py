"""Which subdirectories of a project tree are walked for first-party Python files."""

__all__ = ["PRUNED_DIR_NAMES", "walkable_dirs"]

PRUNED_DIR_NAMES = {"__pycache__", "venv", "node_modules"}


def walkable_dirs(dirs: list[str]) -> list[str]:
    """Sorted subdirectories to descend into, pruning caches, venvs, node_modules and dot-directories."""
    return sorted(d for d in dirs if d not in PRUNED_DIR_NAMES and not d.startswith("."))
