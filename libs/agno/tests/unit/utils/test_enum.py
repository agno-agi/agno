import pytest

from agno.utils.enum import ExtendedEnum


class Color(ExtendedEnum):
    RED = "red"
    BLUE = "blue"


def test_extended_enum_from_str_handles_unhashable_input():
    assert Color.from_str("red") is Color.RED
    assert Color.from_str(None) is None
    with pytest.raises(NotImplementedError):
        Color.from_str(["red"])  # type: ignore[arg-type]
