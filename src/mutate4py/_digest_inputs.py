"""Build the plain DigestInputs a function digest reads, with record paths made relative to rootdir."""

import os
from collections.abc import Mapping
from pathlib import Path

from mutate4py._importing_tests import AllTests
from mutate4py._measure_record import MeasureRecord
from mutate4py._tests_digest import DigestInputs

__all__ = ["digest_inputs_from"]


def digest_inputs_from(
    record: MeasureRecord,
    reach: Mapping[str, Mapping[int, frozenset[str]]],
    importing: Mapping[str, "frozenset[str] | AllTests"] | None = None,
) -> DigestInputs:
    return DigestInputs(
        rootdir=Path(record.rootdir),
        reach=reach,
        all_test_files=frozenset(os.path.relpath(test_file, record.rootdir) for test_file in record.test_files),
        importing=dict(importing or {}),
    )
