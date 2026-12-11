"""Per-function tests digest: the test-side inputs a function's score depends on."""

import hashlib
import json
import os
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from pathlib import Path

from mutate4py._importing_tests import ALL, AllTests
from mutate4py._measure_record import EMPTY_CONTEXT, MeasureRecord, file_of_test
from mutate4py._naming_tests import naming_tests

__all__ = ["DigestInputs", "FunctionUnit", "function_digest"]


@dataclass(frozen=True)
class DigestInputs:
    rootdir: Path
    reach: Mapping[str, Mapping[int, frozenset[str]]]
    all_test_files: frozenset[str]
    importing: Mapping[str, "frozenset[str] | AllTests"] = field(default_factory=dict)
    naming: Mapping[str, frozenset[str]] = field(default_factory=dict)

    @classmethod
    def from_record(
        cls,
        record: MeasureRecord,
        contexts: Mapping[str, Mapping[int, frozenset[str]]],
        importing: Mapping[str, "frozenset[str] | AllTests"],
    ) -> "DigestInputs":
        """The inputs of a session: reaching files per line, the collected test files, and Naming tests per module."""
        return cls(
            rootdir=Path(record.rootdir),
            reach=_reach(contexts, _relative_code_files(record)),
            all_test_files=frozenset(os.path.relpath(test_file, record.rootdir) for test_file in record.test_files),
            importing=dict(importing),
            naming=naming_tests(record, contexts),
        )


def _relative_code_files(record: MeasureRecord) -> dict[str, tuple[str, ...]]:
    return {
        nodeid: tuple(os.path.relpath(path, record.rootdir) for path in paths)
        for nodeid, paths in record.test_code_files.items()
    }


def _reach(
    contexts: Mapping[str, Mapping[int, frozenset[str]]], code_files: Mapping[str, tuple[str, ...]]
) -> dict[str, dict[int, frozenset[str]]]:
    return {
        path: {
            line: frozenset().union(*(_files_of(name, code_files) for name in names - {EMPTY_CONTEXT}))
            for line, names in lines.items()
        }
        for path, lines in contexts.items()
    }


def _files_of(context: str, code_files: Mapping[str, tuple[str, ...]]) -> frozenset[str]:
    """The files that hold one test's code: its node id's file, and the project files of its function and classes."""
    return frozenset({file_of_test(context), *code_files.get(context, ())})


@dataclass(frozen=True)
class FunctionUnit:
    """The function whose digest is computed: its source path and FunctionID."""

    path: str
    function_id: str


_MISSING = "missing"


def _content_sha(rootdir: Path, relpath: str) -> str:
    """SHA-256 of a file's bytes; a missing file is a sentinel."""
    path = rootdir / relpath
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else _MISSING


def _module_tests(inputs: DigestInputs, path: str) -> AbstractSet[str]:
    """The test files that reached any line of the module or name it in an import; its Importing tests when none did."""
    reached = {t for tests in inputs.reach.get(path, {}).values() for t in tests}
    named = reached | inputs.naming.get(path, frozenset())
    if named:
        return named
    importing = inputs.importing.get(path, ALL)
    return inputs.all_test_files if importing is ALL else importing


def _reaching_tests(
    inputs: DigestInputs,
    unit: FunctionUnit,
    site_lines: frozenset[int],
    static_lines: frozenset[int],
) -> set[str]:
    by_line = inputs.reach.get(unit.path, {})
    tests = {t for line in site_lines for t in by_line.get(line, frozenset())}
    if static_lines:
        tests |= _module_tests(inputs, unit.path)
    return tests


def function_digest(
    inputs: DigestInputs,
    unit: FunctionUnit,
    site_lines: frozenset[int],
    static_lines: frozenset[int],
) -> str:
    """SHA-256 over sorted (relpath, content SHA-256) pairs of the test files that reach one function."""
    tests = _reaching_tests(inputs, unit, site_lines, static_lines)
    pairs = sorted((rel, _content_sha(inputs.rootdir, rel)) for rel in tests)
    return hashlib.sha256(json.dumps(pairs, separators=(",", ":")).encode()).hexdigest()
