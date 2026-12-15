"""Unit tests for ModelsLabTools class."""

import json
from unittest.mock import patch

import pytest
import requests
from requests.exceptions import RequestException

from agno.models.response import FileType
from agno.tools.models_labs import ModelsLabTools


@pytest.fixture
def mock_requests_post():
    """Mock requests.post to return a canned generation response."""
    with patch("agno.tools.models_labs.requests.post") as mock_post:
        mock_post.return_value.json.return_value = {"status": "success", "eta": 10}
        yield mock_post


def test_generate_media_passes_default_timeout(mock_requests_post):
    """Test that the generation request receives the default HTTP timeout."""
    tools = ModelsLabTools(api_key="test-key")
    tools.generate_media("a sunset over the ocean")

    assert mock_requests_post.call_args[1]["timeout"] == 120


def test_generate_media_passes_configured_timeout(mock_requests_post):
    """Test that the generation request receives the configured HTTP timeout."""
    tools = ModelsLabTools(api_key="test-key", timeout=12)
    tools.generate_media("a sunset over the ocean")

    assert mock_requests_post.call_args[1]["timeout"] == 12


def test_wait_for_media_passes_configured_timeout(mock_requests_post):
    """Test that the fetch request receives the configured HTTP timeout."""
    tools = ModelsLabTools(api_key="test-key", timeout=12)
    tools._wait_for_media("media-id-123", eta=1)

    assert mock_requests_post.call_args[1]["timeout"] == 12


def test_wait_for_media_stops_at_max_wait_time(mock_requests_post):
    """Test that polling gives up once max_wait_time has passed."""
    mock_requests_post.side_effect = RequestException("Read timed out")

    tools = ModelsLabTools(api_key="test-key", max_wait_time=10)
    with patch("agno.tools.models_labs.time.monotonic", side_effect=[0, 0, 1000]):
        success = tools._wait_for_media("media-id-123", eta=1)

    assert success is False
    mock_requests_post.assert_called_once()


@pytest.mark.parametrize("kind,route", [(FileType.MP4, "video"), (FileType.PNG, "images")])
@pytest.mark.parametrize("wait", [False, True])
def test_generate_media_polls_provider_request_id(monkeypatch, kind, route, wait):
    """Test that wait_for_completion polls ModelsLab with the provider request id, not the local UUID."""
    tool = ModelsLabTools(
        api_key="test-key",
        file_type=kind,
        wait_for_completion=wait,
        max_wait_time=2,
    )
    expected_fetch_url = f"https://modelslab.com/api/v6/{route}/fetch/731205"
    link = f"https://example.org/artifact.{kind.value}"
    polls = []

    def respond(session, request, **kwargs):
        if request.url == tool.url:
            data = {
                "status": "processing",
                "id": 731205,
                "eta": 5,
                "future_links": [link],
                "fetch_result": expected_fetch_url,
            }
        else:
            polls.append(request.url)
            data = {"status": "success", "id": 731205, "output": [link]}
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(data).encode()
        return response

    monkeypatch.setattr(requests.Session, "send", respond)
    result = tool.generate_media("offline test")
    artifact = (result.videos or result.images)[0]

    assert artifact.id != "731205"
    assert polls == ([expected_fetch_url] if wait else [])


def test_generate_media_skips_polling_when_provider_id_missing(monkeypatch):
    """Test that missing provider request id does not poll with a local UUID."""
    tool = ModelsLabTools(
        api_key="test-key",
        file_type=FileType.MP4,
        wait_for_completion=True,
        max_wait_time=2,
    )
    polls = []

    def respond(session, request, **kwargs):
        if request.url == tool.url:
            data = {
                "status": "processing",
                "eta": 5,
                "future_links": ["https://example.org/artifact.mp4"],
            }
        else:
            polls.append(request.url)
            data = {"status": "success"}
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(data).encode()
        return response

    monkeypatch.setattr(requests.Session, "send", respond)
    result = tool.generate_media("offline test")

    assert polls == []
    assert result.videos and len(result.videos) == 1


def test_generate_media_reports_timeout_when_polling_fails(monkeypatch):
    """Test that a polling timeout is reflected in the ToolResult content."""
    tool = ModelsLabTools(
        api_key="test-key",
        file_type=FileType.MP4,
        wait_for_completion=True,
        max_wait_time=1,
    )

    def respond(session, request, **kwargs):
        if request.url == tool.url:
            data = {
                "status": "processing",
                "id": 731205,
                "eta": 5,
                "future_links": ["https://example.org/artifact.mp4"],
            }
        else:
            data = {"status": "processing", "id": 731205}
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(data).encode()
        return response

    monkeypatch.setattr(requests.Session, "send", respond)
    monkeypatch.setattr("agno.tools.models_labs.time.sleep", lambda _: None)
    result = tool.generate_media("offline test")

    assert "timed out" in result.content.lower()
