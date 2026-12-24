from decimal import Decimal

import pytest

from askdb.compare import rows_match, rows_match_exact


def test_row_order_and_repeats_are_ignored():
    assert rows_match([(1, "a"), (2, "b"), (2, "b")], [(2, "b"), (1, "a")])


def test_column_order_counts():
    assert not rows_match([("a", 1)], [(1, "a")])


def test_numbers_agree_to_four_decimals():
    assert rows_match([(Decimal("0.33333333"),)], [(1 / 3,)])
    assert not rows_match([(0.3334,)], [(0.3333,)])
    assert not rows_match_exact([(Decimal("0.33333333"),)], [(1 / 3,)])


def test_empty_only_matches_empty():
    assert rows_match([], [])
    assert not rows_match([], [(None,)])


def test_text_is_not_a_number():
    assert not rows_match([("5",)], [(5,)])


@pytest.mark.parametrize("match", [rows_match, rows_match_exact])
def test_arrays_and_json_are_compared(match):
    assert match([([1, 2], {"a": 1})], [([1, 2], {"a": 1})])
    assert not match([([1, 2],)], [([2, 1],)])
