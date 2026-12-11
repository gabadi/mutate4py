"""Measurement parity fixture target: shared lines, annotation-only lines and import-time lines."""

import dataclasses
from typing import NamedTuple

LIMIT = 3


@dataclasses.dataclass
class Point:
    x: int
    y: int = 0

    def total(self) -> int:
        return self.x + self.y


class Pair(NamedTuple):
    left: int
    right: str


def clamp(
    value: int,
    low: int = 0,
) -> int:
    if value < low:
        return low
    return min(value, LIMIT)


def evens(numbers: list[int]) -> list[int]:
    return [n for n in numbers if n % 2 == 0]


def countdown(start: int):
    while start > 0:
        yield start
        start -= 1


def guarded(*, flag: bool) -> str:
    try:
        if flag:
            raise ValueError("flag")
        return "plain"
    except ValueError:
        return "caught"
    finally:
        LAST.append(flag)


LAST: list[bool] = []


def never_called() -> int:
    return LIMIT
