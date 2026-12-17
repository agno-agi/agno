from typing import Dict, Optional, Set, Tuple, TypedDict

import pytest

from agno.utils.common import check_type_compatibility, validate_typed_dict


class Input(TypedDict):
    scores: Dict[str, int]
    tags: Set[int]
    pair: Tuple[int, ...]
    maybe: Optional[int]


def test_check_type_compatibility_rejects_wrong_container_values():
    assert check_type_compatibility("not-a-dict", Dict[str, int]) is False
    assert check_type_compatibility(123, Set[int]) is False
    assert check_type_compatibility("nope", Tuple[int, ...]) is False


def test_check_type_compatibility_accepts_correct_container_values():
    assert check_type_compatibility({"a": 1}, Dict[str, int]) is True
    assert check_type_compatibility({1, 2}, Set[int]) is True
    assert check_type_compatibility((1, 2, 3), Tuple[int, ...]) is True


def test_check_type_compatibility_rejects_wrong_container_elements():
    assert check_type_compatibility({"a": "bad"}, Dict[str, int]) is False
    assert check_type_compatibility({1, "bad"}, Set[int]) is False
    assert check_type_compatibility((1, "bad"), Tuple[int, ...]) is False


def test_check_type_compatibility_still_handles_list_and_optional():
    assert check_type_compatibility([1, 2], list[int]) is True
    assert check_type_compatibility(["x"], list[int]) is False
    assert check_type_compatibility("x", Optional[int]) is False
    assert check_type_compatibility(3, Optional[int]) is True
    assert check_type_compatibility(None, Optional[int]) is True


def test_validate_typed_dict_rejects_wrong_container_values():
    data = {"scores": "not-a-dict", "tags": 123, "pair": "nope", "maybe": 1}
    with pytest.raises(ValueError):
        validate_typed_dict(data, Input)


def test_validate_typed_dict_accepts_correct_container_values():
    data = {"scores": {"a": 1}, "tags": {1, 2}, "pair": (1, 2), "maybe": 3}
    assert validate_typed_dict(data, Input) == data
