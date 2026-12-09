"""The report of a run that skips its Measurement: it runs no Mutant and writes nothing."""

import os
from collections.abc import Sequence

from mutate4py._exit_codes import scored_run_exit_code
from mutate4py._executor import MutantTiming
from mutate4py._manifest import recorded_survivors
from mutate4py._report import _recorded_block_lines
from mutate4py._scoring import ScoredRun

SKIPPED_MEASUREMENT_LINE = "Measurement: skipped (code and tests unchanged since the last scored run)"


def recorded_survivors_kept(written: dict, scored_run: ScoredRun) -> list[tuple[str, dict]]:
    """The survivors the written Manifest keeps on functions this run did not re-score."""
    rescored = scored_run.function_scores([fn["id"] for fn in written["functions"]])
    return [(fid, s) for fid, s in recorded_survivors(written) if fid not in rescored]


def skipped_run_report(
    targets: Sequence[tuple[str, dict]],
    *,
    cwd: str,
    allow_survivors: bool,
) -> tuple[list[str], int]:
    """The lines a skipped run prints for its (path, stored Manifest) targets, and its exit code."""
    recorded = [
        (f"{os.path.relpath(path, cwd)} {fid}", survivor)
        for path, manifest in targets
        for fid, survivor in recorded_survivors(manifest)
    ]
    lines = [
        "",
        SKIPPED_MEASUREMENT_LINE,
        *_recorded_block_lines(recorded),
        "",
        MutantTiming().render(),
    ]
    return lines, scored_run_exit_code(len(recorded), allow_survivors=allow_survivors)
