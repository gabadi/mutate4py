from dataclasses import dataclass

from mutate4py._importing_tests import AllTests

__all__ = ["Narrowed", "Static", "Uncovered"]


@dataclass(frozen=True)
class Narrowed:
    node_ids: frozenset[str]


@dataclass(frozen=True)
class Static:
    tests: "frozenset[str] | AllTests"


@dataclass(frozen=True)
class Uncovered:
    pass
