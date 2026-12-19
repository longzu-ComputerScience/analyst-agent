from evals.uc01.comparator import compare_rows


def test_unordered_alias_numeric_and_duplicates():
    assert compare_rows([{'a': 1}, {'a': 2}], [{'b': 2}, {'b': 1}])
    assert not compare_rows([{'a': 1}, {'a': 1}], [{'a': 1}, {'a': 2}])
    assert not compare_rows([{'a': None}], [{'a': 0}])
    assert not compare_rows([{'a': 100}], [{'a': 100.1}])
    assert compare_rows([{'a': 1.123}], [{'b': 1.124}])


def test_ordered_top_n():
    assert not compare_rows([{'a': 1}, {'a': 2}], [{'a': 2}, {'a': 1}], ordered=True)
