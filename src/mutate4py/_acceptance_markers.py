from collections import Counter


def _is_nested_in(unit: dict, cur: dict) -> bool:
    return unit["id"] != cur["id"] and cur["line"] <= unit["line"] and unit["end_line"] <= cur["end_line"]


def _on_own_lines(cur: dict, nested: list[dict], line: int) -> bool:
    return cur["line"] <= line <= cur["end_line"] and not any(
        unit["line"] <= line <= unit["end_line"] for unit in nested
    )


def markers_on_own_lines(cur: dict, units: list[dict], markers: dict[int, str]) -> Counter[str]:
    nested = [unit for unit in units if _is_nested_in(unit, cur)]
    return Counter(reason for line, reason in markers.items() if _on_own_lines(cur, nested, line))
