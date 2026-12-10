"""Build the plain DigestInputs a function digest reads, with record paths made relative to rootdir."""

import os
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path

from mutate4py._git_tracked import tracked_files
from mutate4py._importing_tests import AllTests
from mutate4py._measure_record import MeasureRecord
from mutate4py._sidecar_io import SIDECAR_SUFFIX
from mutate4py._tests_digest import DigestInputs

__all__ = ["digest_inputs_from", "is_data"]

_NOT_DATA_SUFFIXES = (".py", ".pyc", SIDECAR_SUFFIX)
_TOOL_STATE_DIRS = frozenset({".pytest_cache", ".mutate4py"})
_TEST_FOLDER_NAMES = frozenset({"tests", "test"})


def digest_inputs_from(
    record: MeasureRecord,
    reach: Mapping[str, Mapping[int, frozenset[str]]],
    importing: Mapping[str, "frozenset[str] | AllTests"] | None = None,
) -> DigestInputs:
    rootdir = record.rootdir
    conftests_for = _conftests_for(record, rootdir)
    return DigestInputs(
        rootdir=Path(rootdir),
        reach=reach,
        all_test_files=frozenset(conftests_for),
        conftests_for=conftests_for,
        support_files=frozenset(_support_files(record, rootdir)),
        importing=dict(importing or {}),
        data_files=frozenset(_data_files(record, rootdir)),
    )


def _conftests_for(record: MeasureRecord, rootdir: str) -> dict[str, tuple[str, ...]]:
    return {
        _relative(test_file, rootdir): tuple(
            _relative(conftest, rootdir) for conftest in _chain(test_file, record.conftests)
        )
        for test_file in record.test_files
    }


def _support_files(record: MeasureRecord, rootdir: str) -> set[str]:
    support = {_relative(path, rootdir) for path in record.support_modules}
    if record.inipath is not None:
        support.add(_relative(record.inipath, rootdir))
    return support


def _data_files(record: MeasureRecord, rootdir: str) -> set[str]:
    """The data files under the test roots, minus the subfolders whose test files none of this run collected."""
    roots = _test_roots(record, rootdir)
    files = _candidate_files(rootdir, roots)
    collected = _relatives(record.test_files, rootdir)
    skipped = _uncollected_subfolders(files | collected, roots, collected)
    return {rel for rel in files if is_data(rel) and not _under_any(rel, skipped)}


def _candidate_files(rootdir: str, roots: set[str]) -> set[str]:
    """Every file under the roots: the git-tracked ones inside git, the visible ones outside it."""
    if not roots:
        return set()
    listed = tracked_files(rootdir)
    return _under_roots(listed, roots) if listed is not None else _walked(rootdir, roots)


def _relatives(paths: Iterable[str], rootdir: str) -> set[str]:
    return {_relative(path, rootdir) for path in paths}


def _test_roots(record: MeasureRecord, rootdir: str) -> set[str]:
    """Per collected test file, the outermost tests or test folder above it, else its own folder."""
    return {root for test_file in record.test_files if (root := _test_root(test_file, rootdir)) is not None}


def _test_root(test_file: str, rootdir: str) -> str | None:
    """The rootdir-relative root of one test file; None when the file sits directly in rootdir."""
    directory = os.path.dirname(test_file)
    named = None
    candidate = directory
    while candidate.startswith(rootdir + os.sep):
        if os.path.basename(candidate) in _TEST_FOLDER_NAMES:
            named = candidate
        candidate = os.path.dirname(candidate)
    chosen = named if named is not None else directory
    return _relative(chosen, rootdir) if chosen.startswith(rootdir + os.sep) else None


def _under_roots(listed: Iterable[str], roots: Iterable[str]) -> set[str]:
    return {rel for rel in listed if _under_any(rel, roots)}


def _uncollected_subfolders(candidates: Iterable[str], roots: set[str], collected: set[str]) -> set[str]:
    """The subfolders of a root that hold test files, none of them collected by this run."""
    test_files = [rel for rel in candidates if _is_test_file(rel)]
    return _folders_holding(test_files, roots) - _folders_holding(collected, roots)


def _folders_holding(rels: Iterable[str], roots: set[str]) -> set[str]:
    """The folders strictly below a root that hold one of rels."""
    return {
        folder
        for rel in rels
        for root in roots
        if _under_any(rel, (root,))
        for folder in _subfolders_between(rel, root)
    }


def _subfolders_between(rel: str, root: str) -> Iterator[str]:
    """The folders from the one holding rel up to, not including, root."""
    folder = os.path.dirname(rel)
    while folder != root:
        yield folder
        folder = os.path.dirname(folder)


def _is_test_file(rel: str) -> bool:
    name = os.path.basename(rel)
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def _under_any(rel: str, folders: Iterable[str]) -> bool:
    return any(rel.startswith(folder + os.sep) for folder in folders)


def _walked(rootdir: str, roots: Iterable[str]) -> set[str]:
    """Outside git: every visible file under each root, pruned of __pycache__, dot-dirs and dot-files."""
    return {
        _relative(os.path.join(directory, name), rootdir)
        for root in roots
        for directory, names in _walk_visible(os.path.join(rootdir, root))
        for name in names
        if not name.startswith(".")
    }


def _walk_visible(root: str) -> Iterable[tuple[str, list[str]]]:
    for directory, subdirectories, names in os.walk(root):
        subdirectories[:] = [name for name in subdirectories if name != "__pycache__" and not name.startswith(".")]
        yield directory, names


def is_data(rel: str) -> bool:
    """Whether the rootdir-relative path `rel` is a data file: not Python, a sidecar, or tool state."""
    return not rel.endswith(_NOT_DATA_SUFFIXES) and _TOOL_STATE_DIRS.isdisjoint(rel.split(os.sep))


def _relative(path: str, rootdir: str) -> str:
    return os.path.relpath(path, rootdir)


def _chain(test_file: str, conftests: Iterable[str]) -> list[str]:
    """The conftests in the test file's directory or any ancestor, sorted."""
    return sorted(conftest for conftest in conftests if test_file.startswith(os.path.dirname(conftest) + os.sep))
