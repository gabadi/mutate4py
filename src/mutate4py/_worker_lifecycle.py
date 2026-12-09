from mutate4py._executor import Executor, ExecutorDescription
from mutate4py._worker_protocol import WorkerProcessError

__all__ = [
    "ParallelRunError",
    "WorkerFailureError",
    "_describe_worker_executor",
    "_prime_worker_executor",
]


class ParallelRunError(Exception):
    pass


class WorkerFailureError(ParallelRunError):
    pass


def _prime_worker_executor(executor: Executor, worker_idx: int) -> None:
    """Prime this Worker's executor; a protocol failure becomes a WorkerFailureError."""
    try:
        executor.prime()
    except WorkerProcessError as e:
        raise WorkerFailureError(f"worker-{worker_idx} could not start: {e}") from e


def _describe_worker_executor(executor: Executor, worker_idx: int) -> ExecutorDescription:
    """Describe this Worker's primed executor; a protocol failure becomes a WorkerFailureError."""
    try:
        return executor.describe()
    except WorkerProcessError as e:
        raise WorkerFailureError(f"worker-{worker_idx} could not describe its executor: {e}") from e
