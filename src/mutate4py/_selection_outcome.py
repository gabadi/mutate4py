from dataclasses import dataclass
from typing import Protocol

from mutate4py._importing_tests import AllTests

__all__ = ["Narrowed", "SelectionSource", "Static", "Uncovered"]


@dataclass(frozen=True)
class Narrowed:
    node_ids: frozenset[str]


@dataclass(frozen=True)
class Static:
    tests: "frozenset[str] | AllTests"


@dataclass(frozen=True)
class Uncovered:
    pass


class SelectionSource(Protocol):
    """What a run asks of a Measurement to pick each Mutant's tests: a rootdir, an outcome per line, node ids."""

    @property
    def rootdir(self) -> str: ...

    def outcome(self, path: str, line: int) -> "Narrowed | Static | Uncovered": ...

    def node_ids_in(self, files: "frozenset[str]") -> list[str]: ...
