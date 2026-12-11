"""A stand-in for `sys.monitoring` that records the calls a SysmonSession makes, and a code object to feed it."""

from types import CodeType, SimpleNamespace

__all__ = ["FakeMonitoring", "RecordingData", "code_named"]


class FakeMonitoring:
    DISABLE = object()
    events = SimpleNamespace(PY_START=1, LINE=2)

    def __init__(self, taken: tuple[int, ...] = (), log: list | None = None) -> None:
        self.log = log
        self.tools = dict.fromkeys(taken, "someone else")
        self.callbacks: dict[tuple[int, int], object] = {}
        self.global_events: dict[int, int] = {}
        self.local_events: list[tuple[int, CodeType, int]] = []
        self.restarts = 0

    def get_tool(self, tool: int) -> str | None:
        return self.tools.get(tool)

    def use_tool_id(self, tool: int, name: str) -> None:
        self.tools[tool] = name

    def free_tool_id(self, tool: int) -> None:
        self.tools.pop(tool, None)

    def register_callback(self, tool: int, event: int, callback: object) -> None:
        self.callbacks[(tool, event)] = callback

    def set_events(self, tool: int, events: int) -> None:
        self.global_events[tool] = events

    def set_local_events(self, tool: int, code: CodeType, events: int) -> None:
        self.local_events.append((tool, code, events))

    def restart_events(self) -> None:
        self.restarts += 1
        if self.log is not None:
            self.log.append(("restart",))

    def callback(self, event: int):
        (found,) = [callback for (_, registered), callback in self.callbacks.items() if registered == event]
        return found


class RecordingData:
    """The two CoverageData calls a session makes, in order."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def set_context(self, context: str) -> None:
        self.calls.append(("context", context))

    def add_lines(self, lines: dict[str, list[int]]) -> None:
        self.calls.append(("lines", {path: sorted(numbers) for path, numbers in lines.items()}))


def code_named(name: str, filename: str) -> CodeType:
    """A function code object with this name, compiled as if it came from `filename`."""
    module = compile(f"def {name}():\n    return 1\n", filename, "exec")
    (code,) = [const for const in module.co_consts if isinstance(const, CodeType)]
    return code
