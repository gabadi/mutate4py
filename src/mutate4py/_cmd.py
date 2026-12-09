"""Low-level argv runner shared by every mutant-execution path: runs an argv with no shell."""

import subprocess
from collections.abc import Mapping

__all__ = ["classify_exit_code", "run_argv"]

_ABORT_EXIT_CODES = {
    4: "usage-error",
    5: "no-tests-collected",
}


def classify_exit_code(returncode: int) -> str:
    """Classify a pytest exit code: 0 survived, 1 killed, 4 or 5 an abort status, anything else errored."""
    if returncode == 0:
        return "survived"
    if returncode == 1:
        return "killed"
    return _ABORT_EXIT_CODES.get(returncode, "errored")


def run_argv(argv: list[str], cwd: str, timeout: float, env: Mapping[str, str] | None = None) -> str:
    """Run argv with no shell; return survived, killed, errored, timeout, or an abort status."""
    try:
        result = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return "timeout"
    except OSError:
        return "errored"
    return classify_exit_code(result.returncode)
