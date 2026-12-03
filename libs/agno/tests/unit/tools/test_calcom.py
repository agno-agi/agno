"""Unit tests for CalComTools."""

from unittest.mock import MagicMock, patch

import pytest

pytest.importorskip("pytz")
pytest.importorskip("requests")

from agno.tools.calcom import CalComTools  # noqa: E402


@pytest.fixture
def calcom_tools():
    return CalComTools(api_key="test_key", event_type_id=123, user_timezone="UTC")


def _booking_response(start: str) -> MagicMock:
    response = MagicMock()
    response.status_code = 201
    response.json.return_value = {"data": {"start": start, "uid": "booking-uid"}}
    return response


def test_create_booking_accepts_z_suffixed_start_time(calcom_tools):
    """The documented YYYY-MM-DDTHH:MM:SSZ format must work on every supported Python."""
    with patch("agno.tools.calcom.requests.post") as mock_post:
        mock_post.return_value = _booking_response("2025-03-20T14:00:00.000Z")

        result = calcom_tools.create_booking(
            start_time="2025-03-20T14:00:00Z", name="Jane Doe", email="jane@example.com"
        )

    assert result == "Booking created successfully for 2025-03-20 14:00 UTC. Booking uid: booking-uid"
    assert mock_post.call_args.kwargs["json"]["start"] == "2025-03-20T14:00:00+00:00"


def test_reschedule_booking_accepts_z_suffixed_start_time(calcom_tools):
    with patch("agno.tools.calcom.requests.post") as mock_post:
        mock_post.return_value = _booking_response("2025-03-21T09:30:00.000Z")

        result = calcom_tools.reschedule_booking(
            booking_uid="booking-uid", new_start_time="2025-03-21T09:30:00Z", reason="Conflict"
        )

    assert result == "Booking rescheduled to 2025-03-21 09:30 UTC. New booking uid: booking-uid"
    assert mock_post.call_args.kwargs["json"]["start"] == "2025-03-21T09:30:00+00:00"


def test_create_booking_converts_offset_start_time_to_utc(calcom_tools):
    with patch("agno.tools.calcom.requests.post") as mock_post:
        mock_post.return_value = _booking_response("2025-03-20T13:00:00.000Z")

        calcom_tools.create_booking(start_time="2025-03-20T14:00:00+01:00", name="Jane Doe", email="jane@example.com")

    assert mock_post.call_args.kwargs["json"]["start"] == "2025-03-20T13:00:00+00:00"


@pytest.mark.parametrize(
    "start_time",
    [
        "2025-03-20T14:00:00z",
        "2025-03-20Z14:00:00+00:00",
    ],
)
def test_create_booking_handles_z_only_as_suffix(calcom_tools, start_time):
    """A lowercase z suffix is UTC, and a Z separator is left for fromisoformat to parse."""
    with patch("agno.tools.calcom.requests.post") as mock_post:
        mock_post.return_value = _booking_response("2025-03-20T14:00:00.000Z")

        calcom_tools.create_booking(start_time=start_time, name="Jane Doe", email="jane@example.com")

    assert mock_post.call_args.kwargs["json"]["start"] == "2025-03-20T14:00:00+00:00"


@pytest.mark.parametrize(
    "new_start_time",
    [
        "2025-03-21T09:30:00z",
        "2025-03-21Z09:30:00+00:00",
    ],
)
def test_reschedule_booking_handles_z_only_as_suffix(calcom_tools, new_start_time):
    with patch("agno.tools.calcom.requests.post") as mock_post:
        mock_post.return_value = _booking_response("2025-03-21T09:30:00.000Z")

        calcom_tools.reschedule_booking(booking_uid="booking-uid", new_start_time=new_start_time, reason="Conflict")

    assert mock_post.call_args.kwargs["json"]["start"] == "2025-03-21T09:30:00+00:00"


def test_booking_rejects_date_only_z_start_time(calcom_tools):
    """A date with a Z suffix has no time, so it must fail before any request is sent."""
    with patch("agno.tools.calcom.requests.post") as mock_post:
        created = calcom_tools.create_booking(start_time="2025-03-20Z", name="Jane Doe", email="jane@example.com")
        rescheduled = calcom_tools.reschedule_booking(
            booking_uid="booking-uid", new_start_time="2025-03-21Z", reason="Conflict"
        )

    assert created == "Error: Invalid isoformat string: '2025-03-20Z'"
    assert rescheduled == "Error: Invalid isoformat string: '2025-03-21Z'"
    mock_post.assert_not_called()
