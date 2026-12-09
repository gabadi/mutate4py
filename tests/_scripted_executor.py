"""A test Executor that answers each run from a script, shared by the serial loop and Worker tests."""

from mutate4py._executor import ExecutorDescription


class ScriptedExecutor:
    """Answers each run with the next scripted status and records its argv, timeout, flag and file text."""

    def __init__(self, path, statuses):
        self._path = path
        self._statuses = iter(statuses)
        self.calls: list[tuple[list[str], float]] = []
        self.controls: list[bool] = []
        self.seen_sources: list[str] = []

    def prime(self) -> None:
        pass

    def run(self, args, timeout, *, control=False):
        with open(self._path) as f:
            self.seen_sources.append(f.read())
        self.calls.append((list(args), timeout))
        self.controls.append(control)
        return next(self._statuses)

    def describe(self) -> ExecutorDescription:
        return ExecutorDescription(mode="subprocess", reason="--no-fork")
