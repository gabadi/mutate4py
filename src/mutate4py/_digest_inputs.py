"""Build the plain DigestInputs a function digest reads, with record paths made relative to rootdir."""

import os
from collections.abc import Iterable, Mapping
from pathlib import Path

from mutate4py._git_tracked import tracked_files
from mutate4py._importing_tests import AllTests
from mutate4py._measure_record import MeasureRecord
from mutate4py._sidecar_io import SIDECAR_SUFFIX
from mutate4py._tests_digest import DigestInputs

__all__ = ["digest_inputs_from", "is_data"]

_NOT_DATA_SUFFIXES = (".py", ".pyc", SIDECAR_SUFFIX)
_TOOL_STATE_DIRS = frozenset({".pytest_cache", ".mutate4py"})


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
    """The data files under the folders of the collected test files: git-tracked, or walked outside git."""
    folders = _collected_folders(record, rootdir)
    if not folders:
        return set()
    listed = tracked_files(rootdir)
    if listed is None:
        return _walked(rootdir, folders)
    return {rel for rel in listed if is_data(rel) and _under_any(rel, folders)}


def _collected_folders(record: MeasureRecord, rootdir: str) -> set[str]:
    """The rootdir-relative directory of each collected test file; a test file directly in rootdir adds none."""
    return {
        _relative(os.path.dirname(test_file), rootdir)
        for test_file in record.test_files
        if os.path.dirname(test_file).startswith(rootdir + os.sep)
    }


def _under_any(rel: str, folders: Iterable[str]) -> bool:
    return any(rel.startswith(folder + os.sep) for folder in folders)


def _walked(rootdir: str, folders: Iterable[str]) -> set[str]:
    """Outside git: the visible non-Python files under each folder, pruned of __pycache__ and dot-dirs."""
    return {
        _relative(os.path.join(directory, name), rootdir)
        for folder in folders
        for directory, names in _walk_visible(os.path.join(rootdir, folder))
        for name in names
        if _is_data_name(name)
    }


def _walk_visible(root: str) -> Iterable[tuple[str, list[str]]]:
    for directory, subdirectories, names in os.walk(root):
        subdirectories[:] = [name for name in subdirectories if name != "__pycache__" and not name.startswith(".")]
        yield directory, names


def _is_data_name(name: str) -> bool:
    return not (name.endswith(".py") or name.endswith(SIDECAR_SUFFIX) or name.startswith("."))


def is_data(rel: str) -> bool:
    """Whether the rootdir-relative path `rel` is a data file: not Python, a sidecar, or tool state."""
    return not rel.endswith(_NOT_DATA_SUFFIXES) and _TOOL_STATE_DIRS.isdisjoint(rel.split(os.sep))


def _relative(path: str, rootdir: str) -> str:
    return os.path.relpath(path, rootdir)


def _chain(test_file: str, conftests: Iterable[str]) -> list[str]:
    """The conftests in the test file's directory or any ancestor, sorted."""
    return sorted(conftest for conftest in conftests if test_file.startswith(os.path.dirname(conftest) + os.sep))
