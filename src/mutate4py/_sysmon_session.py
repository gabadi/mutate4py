"""What a sysmon Measurement adds to coverage.py's core: the core choice, re-armed events, annotate lines."""

import functools
import os
import sys
from collections.abc import Iterable, Sequence

__all__ = ["EMPTY_CONTEXT", "NO_FREE_TOOL_ID_EXIT", "NoFreeToolId", "SysmonSession", "measurement_core", "session_for"]

EMPTY_CONTEXT = ""
NO_FREE_TOOL_ID_EXIT = 69
_SYSMON_FROM = (3, 14)
_TOOL_ID_PREFERENCE = (3, 4, 5)
_ANNOTATE = "__annotate__"


class NoFreeToolId(RuntimeError):
    """None of the sys.monitoring tool ids the session may take is free."""


def measurement_core(version_info: Sequence[object]) -> str:
    """`sysmon` on the Python versions where coverage.py makes it its default core, else `ctrace`."""
    return "sysmon" if tuple(version_info) >= _SYSMON_FROM else "ctrace"


def session_for(core: str, include: Iterable[str], monitoring=None):
    """A started session for the sysmon core, else None; the bootstrap calls it before it imports any mutate4py code."""
    return SysmonSession(monitoring or sys.monitoring, include) if core == "sysmon" else None


def _claim_tool(monitoring) -> int:
    for tool in _TOOL_ID_PREFERENCE:
        if monitoring.get_tool(tool) is None:
            monitoring.use_tool_id(tool, "mutate4py")
            return tool
    raise NoFreeToolId("no sys.monitoring tool id is free")


@functools.cache
def _real_path(filename: str) -> str:
    return os.path.realpath(filename)


class SysmonSession:
    """Gives the sysmon core's per-test line map every pair the ctrace one has: re-armed events and annotate lines."""

    def __init__(self, monitoring, include: Iterable[str]) -> None:
        self._monitoring = monitoring
        self._include = frozenset(include)
        self._context = EMPTY_CONTEXT
        self._lines: dict[str, dict[str, set[int]]] = {}
        self._tool = _claim_tool(monitoring)
        events = monitoring.events
        monitoring.register_callback(self._tool, events.PY_START, self._function_started)
        monitoring.register_callback(self._tool, events.LINE, self._line_ran)
        monitoring.set_events(self._tool, events.PY_START)

    def context_switched(self, context: str) -> None:
        """Make every line fire again under the new context, which later annotate lines belong to."""
        self._context = context
        self._monitoring.restart_events()

    def finish(self, data) -> None:
        """Add the annotate lines to the coverage data under their contexts, then stop watching."""
        for context, files in self._lines.items():
            data.set_context(context)
            data.add_lines(files)
        data.set_context(EMPTY_CONTEXT)
        self._monitoring.set_events(self._tool, 0)
        self._monitoring.free_tool_id(self._tool)

    def _function_started(self, code, instruction_offset):
        if code.co_name == _ANNOTATE and _real_path(code.co_filename) in self._include:
            self._monitoring.set_local_events(self._tool, code, self._monitoring.events.LINE)
        return self._monitoring.DISABLE

    def _line_ran(self, code, line_number):
        files = self._lines.setdefault(self._context, {})
        files.setdefault(_real_path(code.co_filename), set()).add(line_number)
        return self._monitoring.DISABLE
