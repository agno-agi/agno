from agno.utils.common import is_empty


def test_is_empty_handles_non_sized_values():
    assert is_empty(None) is True
    assert is_empty("") is True
    assert is_empty([]) is True
    assert is_empty({}) is True
    assert is_empty(0) is False
    assert is_empty(42) is False
    assert is_empty(False) is False
    assert is_empty("ok") is False
