"""Decide whether two sets of rows give the same answer.

Both rules follow BIRD's scorer: the order of rows and repeated rows don't matter,
the order of columns does.
"""

from collections.abc import Sequence
from decimal import Decimal


def rows_match(got: Sequence[tuple], expected: Sequence[tuple]) -> bool:
    """The rule behind the headline score: numbers must agree to 4 decimal places."""
    return _as_set(got, places=4) == _as_set(expected, places=4)


def rows_match_exact(got: Sequence[tuple], expected: Sequence[tuple]) -> bool:
    """BIRD's own rule, for comparing with its published table: values must be identical."""
    return _as_set(got, places=None) == _as_set(expected, places=None)


def _as_set(rows: Sequence[tuple], places: int | None) -> set[tuple]:
    return {freeze(tuple(row), places) for row in rows}


def freeze(value, places: int | None):
    """Turn any value from PostgreSQL into something a set can hold."""
    if isinstance(value, (list, tuple)):
        return tuple(freeze(item, places) for item in value)
    if isinstance(value, dict):
        return tuple(sorted((key, freeze(item, places)) for key, item in value.items()))
    if places is not None and isinstance(value, (float, Decimal)):
        return round(float(value), places)
    return value
