import pytest

from agno.utils.dttm import to_epoch_s


def test_to_epoch_s_rejects_bool_and_non_finite_floats():
    with pytest.raises(TypeError, match="bool"):
        to_epoch_s(True)  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="bool"):
        to_epoch_s(False)  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="Non-finite"):
        to_epoch_s(float("nan"))

    with pytest.raises(ValueError, match="Non-finite"):
        to_epoch_s(float("inf"))

    assert to_epoch_s(1700000000) == 1700000000
