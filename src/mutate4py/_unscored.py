"""Which functions a run scores because no stored score block covers them."""

from mutate4py._manifest import _scored_fields


def unscored_functions(existing: dict | None, current: dict) -> set[str]:
    """Ids of current functions with no stored score block; None (no stored Manifest) gives none."""
    if existing is None:
        return set()
    scored = {fn["id"] for fn in existing["functions"] if _scored_fields(fn) is not None}
    return {fn["id"] for fn in current["functions"]} - scored
