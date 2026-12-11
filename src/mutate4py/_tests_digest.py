"""Per-function tests digest: the test-side inputs a function's score depends on."""

import hashlib
import json
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from pathlib import Path

from mutate4py._importing_tests import ALL, AllTests

__all__ = ["DigestInputs", "FunctionUnit", "function_digest"]


@dataclass(frozen=True)
class DigestInputs:
    rootdir: Path
    reach: Mapping[str, Mapping[int, frozenset[str]]]
    all_test_files: frozenset[str]
    importing: Mapping[str, "frozenset[str] | AllTests"] = field(default_factory=dict)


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
    """The test files that reached any line of the module; its Importing tests when none did."""
    reached = {t for tests in inputs.reach.get(path, {}).values() for t in tests}
    if reached:
        return reached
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
