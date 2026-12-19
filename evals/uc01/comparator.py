from decimal import Decimal
from math import isclose


def value_equal(a, b):
    if a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float, Decimal)) and isinstance(b, (int, float, Decimal)):
        if isinstance(a, int) or isinstance(b, int):
            return Decimal(str(a)) == Decimal(str(b))
        return isclose(float(a), float(b), rel_tol=0.005, abs_tol=1e-8)
    return a == b


def compare_rows(expected, actual, ordered=False):
    if len(expected) != len(actual):
        return False
    def equal(left, right):
        # SQL aliases may differ; the ordered select-list must preserve meaning.
        a, b = list(left.values()), list(right.values())
        return len(a) == len(b) and all(value_equal(x, y) for x, y in zip(a, b))
    if ordered:
        return all(equal(a, b) for a, b in zip(expected, actual))
    unmatched = list(actual)
    for row in expected:
        match = next((i for i, candidate in enumerate(unmatched) if equal(row, candidate)), None)
        if match is None:
            return False
        unmatched.pop(match)
    return not unmatched
