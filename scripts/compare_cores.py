"""Measure a project under the ctrace core and under the sysmon core, then print how their Test maps differ."""

import argparse
import glob
import os
import sys
import tempfile
from collections.abc import Iterable, Sequence

from mutate4py._measure_record import EMPTY_CONTEXT
from mutate4py._measurement import MeasureRequest, Measurement, Narrowed, measure

CORES = ("ctrace", "sysmon")

Pair = tuple[str, int, str]


def pairs_of(measurement: Measurement, paths: Iterable[str]) -> set[Pair]:
    """Every (path, line, context) the Measurement holds, with the Empty context as an empty string."""
    found: set[Pair] = set()
    for path in paths:
        empty = measurement.empty_lines(path)
        for line in measurement.covered_lines(path):
            outcome = measurement.outcome(path, line)
            named = outcome.node_ids if isinstance(outcome, Narrowed) else frozenset()
            found.update((path, line, context) for context in named)
            if line in empty:
                found.add((path, line, EMPTY_CONTEXT))
    return found


def report_lines(ctrace: set[Pair], sysmon: set[Pair]) -> list[str]:
    """The counts that say whether the two maps are the same."""
    only_ctrace = ctrace - sysmon
    only_sysmon = sysmon - ctrace
    differing = {(path, line) for path, line, _ in only_ctrace | only_sysmon}
    return [
        f"lines: ctrace={len({(p, n) for p, n, _ in ctrace})} sysmon={len({(p, n) for p, n, _ in sysmon})}",
        f"(line, context) pairs: ctrace={len(ctrace)} sysmon={len(sysmon)}",
        f"pairs only in ctrace: {len(only_ctrace)}",
        f"pairs only in sysmon: {len(only_sysmon)}",
        f"lines whose contexts differ: {len(differing)}",
        f"identical: {not only_ctrace and not only_sysmon}",
    ]


def _targets(cwd: str, target_root: str, exclude: Sequence[str]) -> tuple[str, ...]:
    found = glob.glob(os.path.join(cwd, target_root, "**", "*.py"), recursive=True)
    relative = (os.path.relpath(path, cwd) for path in found)
    return tuple(sorted(path for path in relative if not any(part in path for part in exclude)))


def _measure(core: str, cwd: str, targets: tuple[str, ...], pytest_args: Sequence[str]) -> Measurement:
    with tempfile.TemporaryDirectory(prefix="mutate4py-compare-") as scratch:
        return measure(
            MeasureRequest(
                cwd=cwd, pytest_args=tuple(pytest_args), target_files=targets, scratch_dir=scratch, core=core
            )
        )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare the ctrace and the sysmon Test map of one project.")
    parser.add_argument("cwd", help="the project directory the Measurement runs in")
    parser.add_argument("target_root", help="the folder, below cwd, whose Python files are measured")
    parser.add_argument("--exclude", action="append", default=[], help="leave out the files whose path holds this text")
    parser.add_argument("pytest_args", nargs=argparse.REMAINDER, help="after --: the pytest arguments")
    args = parser.parse_args(argv)
    cwd = os.path.abspath(args.cwd)
    targets = _targets(cwd, args.target_root, args.exclude)
    pytest_args = args.pytest_args[1:] if args.pytest_args[:1] == ["--"] else args.pytest_args
    paths = [os.path.join(cwd, target) for target in targets]
    pairs = {core: pairs_of(_measure(core, cwd, targets, pytest_args), paths) for core in CORES}
    lines = report_lines(pairs["ctrace"], pairs["sysmon"])
    sys.stdout.write("\n".join([f"files: {len(targets)}", *lines]) + "\n")
    return 0 if lines[-1].endswith("True") else 1


if __name__ == "__main__":
    sys.exit(main())
