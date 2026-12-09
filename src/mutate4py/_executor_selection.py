"""Executor selection: the forking executor when requested and eligible for this process, subprocess otherwise."""

import dataclasses
import logging
from collections.abc import Sequence

from mutate4py._executor import Executor
from mutate4py._plugin_neutralisation import disabled_plugin_args

_logger = logging.getLogger(__name__)

__all__ = ["ForkingOptions", "_prepare_executor", "select_executor"]


@dataclasses.dataclass(frozen=True)
class ForkingOptions:
    """What a forking executor primes with: the run's -p no:<name> blocks and the lines seen run at import."""

    prime_args: tuple[str, ...] = ()
    ran_at_import: frozenset[int] = frozenset()


def select_executor(
    *,
    no_fork_reason: str | None,
    cwd: str,
    guarded_path: str,
    pytest_args: Sequence[str] = (),
    ran_at_import: frozenset[int] = frozenset(),
) -> Executor:
    """Pick a primed fork server when forking is wanted and possible, else a primed subprocess executor."""
    if no_fork_reason is None and _can_fork():
        return _primed_fork_server(cwd, guarded_path, pytest_args, ran_at_import)
    return _prepare_executor(
        requested=no_fork_reason is None, cwd=cwd, guarded_path=guarded_path, no_fork_reason=no_fork_reason or ""
    )


def _can_fork() -> bool:
    from mutate4py._forking_executor import is_available

    return is_available()


def _primed_fork_server(
    cwd: str, guarded_path: str, pytest_args: Sequence[str], ran_at_import: frozenset[int]
) -> Executor:
    from mutate4py._worker_protocol import fork_server

    server = fork_server(
        cwd=cwd,
        guarded_path=guarded_path,
        prime_args=disabled_plugin_args(list(pytest_args)),
        ran_at_import=ran_at_import,
    )
    server.prime()
    return server


def _prepare_executor(
    *,
    requested: bool,
    cwd: str,
    guarded_path: str,
    no_fork_reason: str = "--no-fork",
    forking: ForkingOptions = ForkingOptions(),
) -> Executor:
    """Return a primed Executor: the forking executor when requested and eligible, subprocess otherwise."""
    reason = no_fork_reason
    if requested:
        from mutate4py._forking_executor import ForkingExecutor, ForkingExecutorUnavailable, is_available

        if not is_available():
            reason = "the forking executor needs a POSIX platform"
            _logger.info("note: the forking executor needs a POSIX platform; using the subprocess executor instead.")
        else:
            executor = ForkingExecutor(
                cwd=cwd, guarded_path=guarded_path, prime_args=forking.prime_args, ran_at_import=forking.ran_at_import
            )
            try:
                executor.prime()
                return executor
            except ForkingExecutorUnavailable as exc:
                reason = exc.reason
                _logger.info(f"note: {reason}; using the subprocess executor instead.")

    from mutate4py._subprocess_executor import SubprocessExecutor

    executor = SubprocessExecutor(cwd=cwd, guarded_path=guarded_path, reason=reason)
    executor.prime()
    return executor
