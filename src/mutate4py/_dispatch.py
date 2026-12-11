"""CLI dispatch: resolve targets, route by arity to a single-file or batch run, and aggregate exit codes."""

import argparse
import dataclasses
import logging
import os
import shlex
import sys
import time

from mutate4py._cli_validation import check_run_env
from mutate4py._executor import MutantTiming
from mutate4py._exit_codes import EXIT_USAGE, worse_exit_code
from mutate4py._measurement import CoverageCoreRefused, Measurement, MeasurementFailed, measure_in_scratch
from mutate4py._report import batch_summary_lines, measurement_failure
from mutate4py._runner import (
    RunMutationsRequest,
    check_manifest,
    run_mutations,
    run_scan,
    update_manifest,
)
from mutate4py._skip_facts import skipped_manifests
from mutate4py._skipped_run import skipped_run_report
from mutate4py._target_resolution import (
    NoFilesToProcessError,
    _collect_py_files,
    _dedup_by_realpath,
    _expand_roots,
    _is_excluded,
)
from mutate4py._workspace import _discover_workspace_roots, _workspace_exclude_dirs

_logger = logging.getLogger(__name__)


def _load_source(path: str) -> str:
    """Read source file; exit with error if unreadable."""
    try:
        with open(path) as f:
            return f.read()
    except (FileNotFoundError, PermissionError, IsADirectoryError) as exc:
        _logger.error(f"error: {exc}")
        sys.exit(2)


def _syntax_error_reason(exc: SyntaxError) -> str:
    """Human-readable reason for a SyntaxError, independent of ast.parse's filename."""
    if exc.lineno is not None:
        return f"{exc.msg} (line {exc.lineno})"
    return exc.msg


def _report_parse_error(path: str, exc: SyntaxError) -> None:
    _logger.error(f"error: cannot parse {path}: {_syntax_error_reason(exc)}")


def _parse_pytest_args(raw: str | None) -> list[str]:
    """Parse --pytest-args into a token list; exit on malformed quoting."""
    if not raw:
        return []
    try:
        return shlex.split(raw)
    except ValueError as exc:
        _logger.error(f"error: --pytest-args value {raw!r} could not be parsed: {exc}")
        sys.exit(2)


def _run_scan(args: argparse.Namespace, path: str, source: str) -> None:
    """Execute --scan logic: count the sites; coverage-free, so no Measurement runs."""
    run_scan(
        path=path,
        source=source,
        warning_threshold=args.warning_threshold,
        manifest_file=args.manifest_file,
    )


@dataclasses.dataclass
class BatchShare:
    """The Measurement (None when no file runs Mutants) and timing total (None for a lone file) a run shares."""

    measurement: Measurement | None
    timing: MutantTiming | None


def _run_on_file(
    args: argparse.Namespace,
    py_file: str,
    source: str,
    cwd: str,
    batch: BatchShare | None = None,
) -> int:
    batch = batch or BatchShare(None, None)
    if args.check_manifest:
        return check_manifest(path=py_file, source=source, manifest_file=args.manifest_file)
    if args.update_manifest:
        update_manifest(path=py_file, source=source, manifest_file=args.manifest_file)
        return 0
    if args.scan:
        _run_scan(args, py_file, source)
        return 0
    max_workers = args.max_workers if args.max_workers is not None else 0
    return run_mutations(
        RunMutationsRequest(
            path=py_file,
            source=source,
            pytest_args=args.pytest_args,
            timeout_factor=args.timeout_factor,
            min_timeout=args.min_timeout,
            warning_threshold=args.warning_threshold,
            max_workers=max_workers,
            cwd=cwd,
            measurement=batch.measurement,
            timing_sink=batch.timing,
            manifest_file=args.manifest_file,
            forking_requested=not args.no_fork,
            allow_survivors=args.allow_survivors,
        )
    )


def _needs_measurement(files: list[str], args: argparse.Namespace) -> bool:
    """A shared Measurement is only needed when the run will actually execute mutants."""
    return bool(files) and not (args.scan or args.update_manifest or args.check_manifest)


def _exit_if_skipped(args: argparse.Namespace, files: list[str]) -> None:
    """Exit with the skipped-run report when every target's stored Manifest lets this run skip its Measurement."""
    if not _needs_measurement(files, args):
        return
    cwd = os.getcwd()
    manifests = skipped_manifests(
        files,
        args.pytest_args,
        cwd,
        manifest_file=args.manifest_file,
    )
    if manifests is None:
        return
    lines, code = skipped_run_report(list(zip(files, manifests)), cwd=cwd, allow_survivors=args.allow_survivors)
    _logger.info("\n".join(lines))
    sys.exit(code)


def _prepare_directory_measurement(args: argparse.Namespace, files: list[str], cwd: str) -> Measurement:
    """Take the one Measurement a directory run shares across its files; exit on failure."""
    try:
        return measure_in_scratch(
            cwd=cwd,
            pytest_args=args.pytest_args,
            target_files=tuple(os.path.abspath(path) for path in files),
        )
    except (MeasurementFailed, CoverageCoreRefused) as exc:
        code, message = measurement_failure(exc)
        _logger.error(message)
        sys.exit(code)


def _report_excluded(excluded: list[str]) -> None:
    """Log one line per file --exclude dropped from the walk (--verbose only)."""
    for path in excluded:
        _logger.info(f"Excluded: {path}")


def _collect_union_files(args: argparse.Namespace, roots: list[str], prune_dirs: tuple[str, ...]) -> list[str]:
    """Collect the .py files across all roots in root order, deduped; raise if the union is empty."""
    kept: list[str] = []
    excluded: list[str] = []
    for root in roots:
        result = _collect_py_files(root, args.exclude or (), prune_dirs)
        kept.extend(result.kept)
        excluded.extend(result.excluded)
    kept = _dedup_by_realpath(kept)
    if args.verbose:
        _report_excluded(excluded)
    if not kept:
        raise NoFilesToProcessError()
    return kept


def _run_each_file(
    args: argparse.Namespace,
    files: list[str],
    cwd: str,
    batch: BatchShare,
) -> tuple[int, int]:
    """Run the mode over every file; return (worst code, parse failures) without stopping at a failure."""
    exit_code = 0
    parse_failures = 0
    for py_file in files:
        try:
            exit_code = worse_exit_code(exit_code, _run_on_file(args, py_file, _load_source(py_file), cwd, batch))
        except SyntaxError as exc:
            _report_parse_error(py_file, exc)
            exit_code = worse_exit_code(exit_code, EXIT_USAGE)
            parse_failures += 1
    return exit_code, parse_failures


def _run_files_and_exit(args: argparse.Namespace, files: list[str]) -> None:
    """Run the mode over every file and exit with the most severe per-file code."""
    started = time.monotonic()
    cwd = os.getcwd()
    _exit_if_skipped(args, files)
    measurement = _prepare_directory_measurement(args, files, cwd) if _needs_measurement(files, args) else None
    timing = MutantTiming()
    exit_code, parse_failures = _run_each_file(args, files, cwd, BatchShare(measurement, timing))
    if measurement is not None:
        _logger.info("\n".join(batch_summary_lines(measurement, timing, time.monotonic() - started)))
    if parse_failures:
        _logger.error(f"error: {parse_failures} files could not be parsed")
    sys.exit(exit_code)


def _dispatch_batch(args: argparse.Namespace, roots: list[str], prune_dirs: tuple[str, ...]) -> None:
    """Run one or more resolved roots as one batch with one shared Measurement and one exit code."""
    _run_files_and_exit(args, _collect_union_files(args, roots, prune_dirs))


def _raise_if_target_excluded(args: argparse.Namespace, target: str) -> None:
    """Raise NoFilesToProcessError when the single-file target matches an --exclude pattern."""
    if not _is_excluded(target, args.exclude or ()):
        return
    if args.verbose:
        _logger.info(f"Excluded: {target}")
    raise NoFilesToProcessError()


def _resolve_roots(args: argparse.Namespace) -> tuple[list[str], tuple[str, ...]]:
    """Resolve the positionals (globs included), or autodiscover a uv workspace with its excluded dirs."""
    if args.files:
        return _expand_roots(args.files), ()
    return _discover_workspace_roots(), tuple(_workspace_exclude_dirs())


def _dispatch(args: argparse.Namespace) -> None:
    """Resolve the positionals (or autodiscover a workspace), then route by arity."""
    args.pytest_args = _parse_pytest_args(args.pytest_args)
    roots, prune_dirs = _resolve_roots(args)
    check_run_env(args, roots, os.getcwd())
    if len(roots) > 1:
        _dispatch_batch(args, roots, prune_dirs)
        return
    target = roots[0]
    if os.path.isdir(target):
        _dispatch_batch(args, [target], prune_dirs)
        return
    source = _load_source(target)
    _raise_if_target_excluded(args, target)
    _exit_if_skipped(args, [target])
    try:
        sys.exit(_run_on_file(args, target, source, os.getcwd()))
    except SyntaxError as exc:
        _report_parse_error(target, exc)
        sys.exit(2)
