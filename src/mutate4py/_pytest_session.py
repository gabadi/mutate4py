"""What a pytest run reads, located the way pytest locates it: collection roots, search starts and conftests."""

import os
import re

from mutate4py._pytest_argv import VALUE_OPTIONS, flag_tokens, positional_tokens
from mutate4py._pytest_config import configured_testpaths
from mutate4py._pytest_inifile import ancestors
from mutate4py._py_tree import walkable_dirs

__all__ = ["collection_roots", "conftest_chain", "pytest_start", "run_conftests"]

_SELF_CONTAINED_FLAG = re.compile(r"-[vqsxl]+|--(lf|ff|pdb|trace|strict-markers|no-header)|--[\w-]+=.+|-[a-zA-Z].+")


def positional_roots(cwd: str, tokens: list[str]) -> list[str]:
    """Pytest's positional arguments, resolved against `cwd`; nodeid suffixes (`::name`) are dropped."""
    return [os.path.join(cwd, token.split("::")[0]) for token in positional_tokens(tokens)]


def _is_classified_flag(token: str) -> bool:
    """Whether this reader knows the flag's arity: a value option, or a flag that carries its own value."""
    return token in VALUE_OPTIONS or _SELF_CONTAINED_FLAG.fullmatch(token) is not None


def collection_roots(cwd: str, tokens: list[str]) -> list[str]:
    """Positional arguments, else configured testpaths, else `cwd`; `cwd` when a flag is unclassified."""
    if not all(_is_classified_flag(token) for token in flag_tokens(tokens)):
        return [cwd]
    return positional_roots(cwd, tokens) or configured_testpaths(cwd) or [cwd]


def pytest_start(cwd: str, tokens: list[str]) -> str:
    """Where pytest starts its inifile search: the common ancestor of the existing positional paths, else `cwd`."""
    paths = [path for path in positional_roots(cwd, tokens) if os.path.exists(path)]
    directories = [path if os.path.isdir(path) else os.path.dirname(path) for path in paths]
    return os.path.commonpath(directories) if directories else cwd


def conftest_chain(root: str, bounds: list[str] | None) -> list[str]:
    """The directories above `root`, nearest first, whose conftest pytest loads given the `bounds`."""
    directories = ancestors(os.path.dirname(os.path.abspath(root)))
    if not bounds:
        return directories
    strictly_above = [set(ancestors(bound)[1:]) for bound in bounds]
    return [directory for directory in directories if any(directory not in above for above in strictly_above)]


def _conftests_beneath(root: str) -> list[str]:
    """Every conftest.py in a directory beneath `root` (first-party directories only)."""
    found: list[str] = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = walkable_dirs(dirs)
        found.extend(os.path.join(dirpath, name) for name in files if name == "conftest.py")
    return found


def run_conftests(cwd: str, tokens: list[str], bounds: list[str] | None) -> list[str]:
    """Every conftest.py the run may load: those above each collection root up to `bounds`, and those beneath it."""
    found: list[str] = []
    for root in collection_roots(cwd, tokens):
        found.extend(os.path.join(directory, "conftest.py") for directory in conftest_chain(root, bounds))
        found.extend(_conftests_beneath(root))
    return list(dict.fromkeys(path for path in found if os.path.isfile(path)))
