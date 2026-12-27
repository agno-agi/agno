from datetime import datetime, timedelta, timezone

import pytest

from agno.db.schemas.memory import UserMemory
from agno.utils.dttm import to_epoch_s


@pytest.mark.parametrize("value", [True, False])
def test_to_epoch_s_rejects_bool(value):
    with pytest.raises(TypeError, match="bool"):
        to_epoch_s(value)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_to_epoch_s_rejects_non_finite_floats(value):
    with pytest.raises(ValueError, match="non-finite"):
        to_epoch_s(value)


@pytest.mark.parametrize(
    "value, expected",
    [
        (0, 0),
        (1700000000, 1700000000),
        (1700000000.9, 1700000000),
        ("2023-11-14T22:13:20Z", 1700000000),
        ("2023-11-14T22:13:20", 1700000000),
        (datetime(2023, 11, 14, 22, 13, 20), 1700000000),
        (datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc), 1700000000),
        (datetime(2023, 11, 15, 0, 13, 20, tzinfo=timezone(timedelta(hours=2))), 1700000000),
    ],
)
def test_to_epoch_s_converts_supported_values(value, expected):
    assert to_epoch_s(value) == expected


def test_to_epoch_s_accepts_int_too_large_for_float():
    assert to_epoch_s(10**400) == 10**400


@pytest.mark.parametrize("value", [-0.5, "1969-12-31T23:59:59.500000Z"])
def test_to_epoch_s_truncates_toward_zero_before_epoch(value):
    assert to_epoch_s(value) == 0


def test_to_epoch_s_rejects_unparseable_string():
    with pytest.raises(ValueError, match="Unsupported datetime string"):
        to_epoch_s("not a date")


def test_to_epoch_s_rejects_unsupported_type():
    with pytest.raises(TypeError, match="NoneType"):
        to_epoch_s(None)


def test_user_memory_from_dict_rejects_bool_timestamp():
    with pytest.raises(TypeError, match="bool"):
        UserMemory.from_dict({"memory": "likes tea", "created_at": True})
