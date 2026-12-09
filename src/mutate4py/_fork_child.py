"""How a forked child runs its Mutant (fresh import, swap or fresh interpreter), and the report it sends back."""

import dataclasses
import gc
import os
from collections.abc import Sequence
from types import FunctionType

from mutate4py._code_swap import Refusal, plan_swap
from mutate4py._executor import FileMode

__all__ = [
    "SwapSource",
    "child_mode",
    "live_functions_of",
    "read_report",
    "report_mode",
    "reported_mode",
    "swap_in",
    "swap_side",
]

_REPORTED_MODES = (FileMode.FRESH_IMPORT, FileMode.SWAP, FileMode.FRESH_INTERPRETER)


@dataclasses.dataclass(frozen=True)
class SwapSource:
    """The clean side of every swap: the guarded file's source, its live filename and the lines run at import."""

    clean_source: str
    filename: str
    ran_at_import: frozenset[int]


def swap_side(file_mode: str, guarded_path: str, ran_at_import: frozenset[int]) -> tuple[SwapSource, list]:
    """What every swap child plans from, read at prime: the clean side and live functions, empty unless in swap mode."""
    if file_mode != FileMode.SWAP:
        return SwapSource("", guarded_path, ran_at_import), []
    with open(guarded_path) as f:
        clean_source = f.read()
    live = live_functions_of(guarded_path)
    filename = live[0].__code__.co_filename if live else guarded_path
    return SwapSource(clean_source, filename, ran_at_import), live


def child_mode(file_mode: str, source: SwapSource, guarded_path: str, live: Sequence[FunctionType]) -> FileMode:
    """How this child runs its Mutant, from the guarded file's mode: fresh import, swap or fresh interpreter."""
    if file_mode == FileMode.SWAP:
        return swap_in(source, guarded_path, live)
    return FileMode.FRESH_IMPORT if file_mode == FileMode.FRESH_IMPORT else FileMode.FRESH_INTERPRETER


def swap_in(source: SwapSource, guarded_path: str, live: Sequence[FunctionType]) -> FileMode:
    """Swap the mutated file's function bodies into `live`, or refuse into a fresh interpreter, changing nothing."""
    with open(guarded_path) as f:
        mutated = f.read()
    try:
        plan = plan_swap(source.clean_source, mutated, source.filename, source.ran_at_import)
    except (SyntaxError, ValueError):
        return FileMode.FRESH_INTERPRETER
    if isinstance(plan, Refusal) or isinstance(plan.apply(live), Refusal):
        return FileMode.FRESH_INTERPRETER
    return FileMode.SWAP


def live_functions_of(guarded_path: str) -> list[FunctionType]:
    """Every live function whose code comes from the guarded file, compared by real path."""
    real = os.path.realpath(guarded_path)
    from_guarded = {guarded_path: True}
    live: list[FunctionType] = []
    for obj in gc.get_objects():
        if not isinstance(obj, FunctionType):
            continue
        filename = obj.__code__.co_filename
        if filename not in from_guarded:
            from_guarded[filename] = os.path.realpath(filename) == real
        if from_guarded[filename]:
            live.append(obj)
    return live


def read_report(read_fd: int) -> bytes:
    """Read what the child wrote to its report pipe, closing `read_fd` without blocking on a leftover writer."""
    os.set_blocking(read_fd, False)
    try:
        return os.read(read_fd, 64)
    except BlockingIOError:
        return b""
    finally:
        os.close(read_fd)


def report_mode(write_fd: int, mode: str) -> None:
    """Write the child's mode to its report pipe and close it."""
    os.write(write_fd, mode.encode())
    os.close(write_fd)


def reported_mode(report: bytes) -> FileMode:
    """How a child ran its Mutant, from its report; anything else counts as a fresh interpreter."""
    mode = report.decode(errors="replace")
    return FileMode(mode) if mode in _REPORTED_MODES else FileMode.FRESH_INTERPRETER
