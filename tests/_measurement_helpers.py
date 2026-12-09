"""Builders for an in-memory Measurement, so run-level tests need not run pytest."""

import os

from coverage import CoverageData

from mutate4py._measure_record import MeasureRecord
from mutate4py._measurement import Measurement, measurement_from

__all__ = ["measurement_for", "record_for"]


def record_for(**overrides) -> MeasureRecord:
    fields = {
        "core": "ctrace",
        "collected": 1,
        "args": ("tests",),
        "rootdir": "/proj",
        "inipath": None,
        "tests": {},
        "requested": {},
        "fixture_setups": (),
        "failed": (),
        "test_files": (),
        "conftests": (),
        "support_modules": (),
    }
    fields.update(overrides)
    return MeasureRecord(**fields)


def _record_naming_its_test_files(path: str, lines_by_context: dict[str, list[int]], collected: int) -> MeasureRecord:
    """The record a session would hold for these contexts; each listed test file must exist on disk."""
    rootdir = os.path.dirname(path)
    test_files = sorted({os.path.join(rootdir, context.split("::")[0]) for context in lines_by_context if context})
    return record_for(collected=collected, rootdir=rootdir, test_files=tuple(test_files))


def measurement_for(
    path: str,
    lines_by_context: dict[str, list[int]],
    *,
    wall: float = 1.0,
    collected: int = 1,
    record: MeasureRecord | None = None,
) -> Measurement:
    """A Measurement in which `path`'s lines were reached under each context."""
    data = CoverageData(no_disk=True)
    try:
        for context, lines in lines_by_context.items():
            data.set_context(context)
            data.add_lines({path: lines})
        default = _record_naming_its_test_files(path, lines_by_context, collected)
        return measurement_from(data, record or default, wall=wall)
    finally:
        data.close(force=True)
