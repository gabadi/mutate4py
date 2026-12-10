"""Build the plain DigestInputs a function digest reads, with record paths made relative to rootdir."""

import os
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path

from mutate4py._importing_tests import AllTests
from mutate4py._measure_record import (
    EMPTY_CONTEXT,
    MeasureRecord,
    collection_context,
    file_of_test,
    shared_fixture_context,
)
from mutate4py._sidecar_io import SIDECAR_SUFFIX
from mutate4py._tests_digest import DigestInputs

__all__ = ["digest_inputs_from"]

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
        data_files_for=_data_files_for(record, rootdir),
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
    return support | _data_paths(record.reads.get(EMPTY_CONTEXT, ()), rootdir)


def _data_files_for(record: MeasureRecord, rootdir: str) -> dict[str, frozenset[str]]:
    data = {}
    for test_file, paths in _test_reads(record).items():
        found = _data_paths(paths, rootdir)
        if found:
            data[test_file] = frozenset(found)
    return data


def _test_reads(record: MeasureRecord) -> dict[str, set[str]]:
    """Per test file, the paths its tests read: their own reads, their shared fixtures, and collection reads."""
    set_up: dict[str, set[str]] = defaultdict(set)
    for setup in record.fixture_setups:
        set_up[setup.nodeid].add(setup.fixture)
    by_file: dict[str, set[str]] = {}
    for nodeid, names in record.requested.items():
        paths = set(record.reads.get(nodeid, ()))
        for name in set(names) | set_up[nodeid]:
            paths.update(record.reads.get(shared_fixture_context(name), ()))
        by_file.setdefault(file_of_test(nodeid), set()).update(paths)
    for test_file, paths in by_file.items():
        paths.update(record.reads.get(collection_context(test_file), ()))
    return by_file


def _data_paths(paths: Iterable[str], rootdir: str) -> set[str]:
    """The rootdir-relative paths that are data: under rootdir, and not Python, a sidecar or tool state."""
    relatives = {_relative(path, rootdir) for path in paths if path.startswith(rootdir + os.sep)}
    return {rel for rel in relatives if _is_data(rel)}


def _is_data(rel: str) -> bool:
    return not rel.endswith(_NOT_DATA_SUFFIXES) and _TOOL_STATE_DIRS.isdisjoint(rel.split(os.sep))


def _relative(path: str, rootdir: str) -> str:
    return os.path.relpath(path, rootdir)


def _chain(test_file: str, conftests: Iterable[str]) -> list[str]:
    """The conftests in the test file's directory or any ancestor, sorted."""
    return sorted(conftest for conftest in conftests if test_file.startswith(os.path.dirname(conftest) + os.sep))
