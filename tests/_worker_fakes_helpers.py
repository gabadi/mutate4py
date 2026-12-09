"""Shared test doubles for the Worker tests: a lock-guarded fake Executor and a no-op result sink."""

import threading

from mutate4py._executor import ExecutorDescription


def noop_on_result(result: dict) -> None:
    pass


class FakeExecutor:
    """Minimal Executor stand-in with no forking or subprocess, lock-guarded for shared Worker threads."""

    def __init__(self, status: str, description: ExecutorDescription | None = None) -> None:
        self._status = status
        self._description = description or ExecutorDescription(mode="subprocess", reason="--no-fork")
        self._lock = threading.Lock()
        self.calls: list[list[str]] = []
        self.prime_calls = 0
        self.closed = False
        self.controls: list[bool] = []

    def close(self) -> None:
        self.closed = True

    def prime(self) -> None:
        with self._lock:
            self.prime_calls += 1

    def run(self, args: list[str], timeout: float, *, control: bool = False) -> str:
        with self._lock:
            self.calls.append(args)
            self.controls.append(control)
        return self._status

    def describe(self) -> ExecutorDescription:
        return self._description

    def fresh_interpreter(self) -> "FakeExecutor":
        return self
