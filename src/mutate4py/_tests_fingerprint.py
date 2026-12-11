"""Pytest-run fingerprint: the digest of every input a Measurement reads, and the no-change skip predicate."""

import dataclasses
import hashlib
import importlib.metadata
import json
import os
import shlex
import sys
import tomllib
import uuid
from collections.abc import Iterable, Sequence

from mutate4py._git_tracked import tracked_files
from mutate4py._manifest import strip_manifest
from mutate4py._py_tree import PRUNED_DIR_NAMES, walkable_dirs
from mutate4py._pytest_inifile import (
    CONFIG_FILE_OPTIONS,
    accepted_inifiles,
    ancestors,
    conftest_bounds,
    inifile_dir,
    option_values,
    up_to,
)
from mutate4py._pytest_session import collection_roots, conftest_chain, pytest_start
from mutate4py._sidecar_io import SIDECAR_SUFFIX

_NOT_DATA_SUFFIXES = (".py", ".pyc", SIDECAR_SUFFIX)
_NOT_DATA_DIRS = PRUNED_DIR_NAMES | frozenset({".pytest_cache", ".mutate4py", ".venv"})
_LOCKFILES = frozenset({"uv.lock", "poetry.lock", "pdm.lock", "Pipfile.lock"})


@dataclasses.dataclass(frozen=True)
class TargetFacts:
    proven_fingerprint: str | None
    source_unchanged: bool
    fully_scored: bool
    accepted_markers_intact: bool


def _target_skippable(facts: TargetFacts, fresh_fingerprint: str) -> bool:
    return (
        facts.proven_fingerprint == fresh_fingerprint
        and facts.source_unchanged
        and facts.fully_scored
        and facts.accepted_markers_intact
    )


def can_skip_measurement(targets: Sequence[TargetFacts], fresh_fingerprint: str) -> bool:
    """True when the run may skip the Measurement and every Mutant (spec §5b)."""
    if not targets:
        return False
    return all(_target_skippable(facts, fresh_fingerprint) for facts in targets)


def _hashable(path: str, content: bytes) -> bytes:
    """What a file's digest reads: a Python file's body with its footer stripped, any other file whole."""
    if not path.endswith(".py"):
        return content
    return strip_manifest(content.decode("utf-8", errors="surrogateescape")).encode("utf-8", errors="surrogateescape")


def _file_sha(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(_hashable(path, handle.read())).hexdigest()


def _py_inputs(root: str, base: str) -> list[tuple[str, str]]:
    """(base-relative path, content sha) for every *.py under `root`."""
    found: list[tuple[str, str]] = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = walkable_dirs(dirs)
        for name in files:
            if name.endswith(".py"):
                path = os.path.join(dirpath, name)
                found.append((os.path.relpath(path, base), _file_sha(path)))
    return found


def _file_input(path: str, base: str) -> tuple[str, str]:
    """One named file's (base-relative path, content sha); a missing file records "absent"."""
    return os.path.relpath(path, base), (_file_sha(path) if os.path.isfile(path) else "absent")


def _is_data(rel: str) -> bool:
    """Whether the cwd-relative path `rel` is a data file: not Python, a sidecar, a lockfile, or tool state."""
    return (
        not rel.endswith(_NOT_DATA_SUFFIXES)
        and os.path.basename(rel) not in _LOCKFILES
        and _NOT_DATA_DIRS.isdisjoint(rel.split(os.sep))
    )


def _tracked_data_inputs(cwd: str, tracked: frozenset[str] | None) -> list[tuple[str, str]]:
    """(cwd-relative path, sha) of every data file under cwd that git tracks or does not ignore."""
    if tracked is None:
        return []
    return [_file_input(os.path.join(cwd, rel), cwd) for rel in sorted(tracked) if _is_data(rel)]


def _root_inputs(root: str, base: str) -> list[tuple[str, str]]:
    """Inputs under one collection root: every *.py beneath a directory, or the one named file."""
    if os.path.isdir(root):
        return _py_inputs(root, base)
    return [_file_input(root, base)]


def _existing_file_input(path: str, base: str) -> list[tuple[str, str]]:
    """The file's (base-relative path, content sha), or nothing when it does not exist."""
    return [(os.path.relpath(path, base), _file_sha(path))] if os.path.isfile(path) else []


def _pyproject_pytest_table(path: str) -> str:
    """The `[tool.pytest]` table of the pyproject.toml at `path` as canonical JSON."""
    try:
        with open(path, "rb") as handle:
            table = tomllib.load(handle).get("tool", {}).get("pytest")
    except (tomllib.TOMLDecodeError, AttributeError):
        return f"unparseable:{_file_sha(path)}"
    return json.dumps(table, sort_keys=True, default=str)


def _config_inputs(directory: str, base: str) -> list[tuple[str, str]]:
    """The pyproject pytest table, the inifile pytest reads hashed whole, and other accepted files by presence."""
    found: list[tuple[str, str]] = []
    pyproject = os.path.join(directory, "pyproject.toml")
    if os.path.isfile(pyproject):
        found.append((os.path.relpath(pyproject, base), _pyproject_pytest_table(pyproject)))
    accepted = accepted_inifiles(directory)
    for path in accepted:
        if os.path.basename(path) != "pyproject.toml":
            found.append((os.path.relpath(path, base), _file_sha(path) if path == accepted[0] else "accepted"))
    return found


def _explicit_config_inputs(cwd: str, tokens: list[str]) -> list[tuple[str, str]]:
    """The file named by each `-c` or `--config-file`, hashed whole, wherever it lives."""
    found: list[tuple[str, str]] = []
    for value in option_values(tokens, *CONFIG_FILE_OPTIONS):
        key, sha = _file_input(os.path.join(cwd, value), cwd)
        found.append((f"<-c {key}>", sha))
    return found


def _config_dirs(cwd: str, roots: list[str], tokens: list[str]) -> list[str]:
    """Each directory pytest may read configuration from, from every start point up to its inifile's directory."""
    if option_values(tokens, *CONFIG_FILE_OPTIONS):
        return []
    rootdirs = [os.path.join(cwd, os.path.expandvars(value)) for value in option_values(tokens, "--rootdir")]
    starts = [cwd, pytest_start(cwd, tokens), *roots, *rootdirs]
    chains = (up_to(ancestors(start), inifile_dir(start)) for start in starts)
    return list(dict.fromkeys(directory for chain in chains for directory in chain))


def _conftest_inputs(root: str, base: str, bounds: list[str] | None) -> list[tuple[str, str]]:
    """Each conftest.py pytest loads for `root`, since it loads each one it finds on the way up."""
    found: list[tuple[str, str]] = []
    for directory in conftest_chain(root, bounds):
        found.extend(_existing_file_input(os.path.join(directory, "conftest.py"), base))
    return found


def _run_config_inputs(cwd: str, roots: list[str], tokens: list[str]) -> list[tuple[str, str]]:
    found = list(_explicit_config_inputs(cwd, tokens))
    for directory in _config_dirs(cwd, roots, tokens):
        found.extend(_config_inputs(directory, cwd))
    return found


def _covers(root: str, path: str) -> bool:
    real = os.path.realpath(root)
    return path == real or path.startswith(real + os.sep)


def outside_roots(cwd: str, pytest_args: str, files: Iterable[str]) -> list[str]:
    """The resolved files that no walk of the collection roots reaches, so that the fingerprint hashes none of them."""
    roots = collection_roots(cwd, shlex.split(pytest_args))
    return [path for path in files if not any(_covers(root, path) for root in roots)]


def _mutate4py_version() -> str:
    try:
        return importlib.metadata.version("mutate4py")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def fingerprint_inputs(cwd: str, pytest_args: str) -> dict[str, str]:
    """Every input the fingerprint hashes, keyed by its base-relative name, each with its content's sha."""
    tokens = shlex.split(pytest_args)
    roots = collection_roots(cwd, tokens)
    bounds = conftest_bounds(cwd, tokens, [cwd, pytest_start(cwd, tokens)])
    tracked = tracked_files(cwd)
    entries: dict[str, str] = {}
    for root in roots:
        entries.update(_root_inputs(root, cwd))
        entries.update(_conftest_inputs(root, cwd, bounds))
    entries.update(_tracked_data_inputs(cwd, tracked))
    entries.update(_run_config_inputs(cwd, roots, tokens))
    entries["<pytest-args>"] = pytest_args
    entries["<python-version>"] = sys.version
    entries["<mutate4py-version>"] = _mutate4py_version()
    return entries


def _digest(cwd: str, pytest_args: str) -> str:
    return hashlib.sha256(json.dumps(sorted(fingerprint_inputs(cwd, pytest_args).items())).encode()).hexdigest()


def tests_fingerprint(cwd: str, pytest_args: str) -> str:
    """SHA-256 over the run's test inputs (spec §5b). Equal fingerprints mean equal digests."""
    try:
        return _digest(cwd, pytest_args)
    except (ValueError, OSError):
        return f"unreadable:{uuid.uuid4().hex}"
