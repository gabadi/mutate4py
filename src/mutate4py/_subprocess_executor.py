"""The subprocess executor: one fresh `sys.executable -m pytest` process per Mutant."""

import os
import sys

from mutate4py._bytecode_cache import invalidate_bytecode_cache
from mutate4py._cmd import run_argv
from mutate4py._executor import ExecutorDescription

__all__ = ["SubprocessExecutor"]


class SubprocessExecutor:
    def __init__(self, cwd: str, guarded_path: str, reason: str = "") -> None:
        self._cwd = cwd
        self._guarded_path = guarded_path
        self._reason = reason

    def prime(self) -> None:
        pass

    def close(self) -> None:
        pass

    def describe(self) -> ExecutorDescription:
        return ExecutorDescription(mode="subprocess", reason=self._reason)

    def fresh_interpreter(self) -> "SubprocessExecutor":
        return self

    def run(
        self,
        args: list[str],
        timeout: float,
        *,
        control: bool,
    ) -> str:
        """Run pytest over args in a fresh process; `control` is ignored, as this executor counts nothing."""
        invalidate_bytecode_cache(self._guarded_path)
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        return run_argv([sys.executable, "-m", "pytest", *args], self._cwd, timeout, env=env)
