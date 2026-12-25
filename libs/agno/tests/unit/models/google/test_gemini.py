import asyncio
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

pytest.importorskip("google.genai")
from google.genai.types import HttpOptions

from agno.exceptions import ModelProviderError
from agno.media import File, Image, Video
from agno.models.google.gemini import Gemini
from agno.models.message import Message


def test_gemini_get_client_with_credentials_vertexai():
    """Test that credentials are correctly passed to the client when vertexai is True."""
    mock_credentials = MagicMock()
    model = Gemini(vertexai=True, project_id="test-project", location="test-location", credentials=mock_credentials)

    with patch("agno.models.google.gemini.genai.Client") as mock_client_cls:
        model.get_client()

        # Verify credentials were passed to the client
        _, kwargs = mock_client_cls.call_args
        assert kwargs["credentials"] == mock_credentials
        assert kwargs["vertexai"] is True
        assert kwargs["project"] == "test-project"
        assert kwargs["location"] == "test-location"


def test_gemini_get_client_without_credentials_vertexai():
    """Test that client is initialized without credentials when not provided in vertexai mode."""
    model = Gemini(vertexai=True, project_id="test-project", location="test-location")

    with patch("agno.models.google.gemini.genai.Client") as mock_client_cls:
        model.get_client()

        # Verify credentials were NOT passed to the client
        _, kwargs = mock_client_cls.call_args
        assert "credentials" not in kwargs
        assert kwargs["vertexai"] is True
        assert "api_version" not in kwargs["http_options"]


def test_gemini_get_client_ai_studio_mode():
    """Test that credentials are NOT passed in Google AI Studio mode (non-vertexai)."""
    mock_credentials = MagicMock()
    # Even if credentials are provided, they shouldn't be passed if vertexai=False
    model = Gemini(vertexai=False, api_key="test-api-key", credentials=mock_credentials)

    with patch("agno.models.google.gemini.genai.Client") as mock_client_cls:
        model.get_client()

        # Verify credentials were NOT passed to the client
        _, kwargs = mock_client_cls.call_args
        assert "credentials" not in kwargs
        assert "api_key" in kwargs
        assert kwargs.get("vertexai") is not True


@pytest.mark.parametrize(
    ("client_params", "expected_version"),
    [
        (None, "v1beta"),
        ({"http_options": {"headers": {"custom-header": "value"}}}, "v1beta"),
        ({"http_options": {"api_version": None}}, "v1beta"),
        ({"http_options": HttpOptions(headers={"custom-header": "value"})}, "v1beta"),
        ({"http_options": {"api_version": "v1"}}, "v1"),
        ({"http_options": HttpOptions(api_version="v1")}, "v1"),
    ],
)
def test_gemini_developer_api_version(client_params, expected_version):
    model = Gemini(api_key="test-key", client_params=client_params)

    with patch("agno.models.google.gemini.genai.Client") as mock_client_cls:
        model.get_client()

    options = mock_client_cls.call_args.kwargs["http_options"]
    assert (options["api_version"] if isinstance(options, dict) else options.api_version) == expected_version


def test_gemini_developer_api_respects_environment_version(monkeypatch):
    monkeypatch.setenv("GOOGLE_GENAI_API_VERSION", "v1")
    model = Gemini(api_key="test-key")

    with patch("agno.models.google.gemini.genai.Client") as mock_client_cls:
        model.get_client()

    assert "api_version" not in mock_client_cls.call_args.kwargs["http_options"]


def test_gemini_developer_version_does_not_change_shared_vertex_options():
    options = {"headers": {"custom-header": "value"}}

    with patch("agno.models.google.gemini.genai.Client") as mock_client_cls:
        Gemini(api_key="test-key", client_params={"http_options": options}).get_client()
        Gemini(
            vertexai=True, project_id="test-project", location="test-location", client_params={"http_options": options}
        ).get_client()

    assert "api_version" not in options
    assert "api_version" not in mock_client_cls.call_args.kwargs["http_options"]


def test_gemini_formats_unexpected_error_message_with_type_when_message_empty():
    model = Gemini(api_key="test-key")

    assert model._format_unexpected_error_message(asyncio.TimeoutError()) == "TimeoutError"


def test_gemini_formats_unexpected_error_message_passes_through_non_empty():
    """When str(e) is non-empty, preserve the original message verbatim so that
    existing log/user-facing semantics do not change."""
    model = Gemini(api_key="test-key")

    assert model._format_unexpected_error_message(ValueError("boom")) == "boom"
    assert (
        model._format_unexpected_error_message(ConnectionResetError("connection reset by peer"))
        == "connection reset by peer"
    )


def test_gemini_invoke_wraps_generic_errors_with_exception_type():
    model = Gemini(api_key="test-key")
    assistant_message = Message(role="assistant")
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = asyncio.TimeoutError()

    with (
        patch.object(model, "get_client", return_value=mock_client),
        patch.object(model, "_format_messages", return_value=([], None)),
        patch.object(model, "get_request_params", return_value={}),
    ):
        with pytest.raises(ModelProviderError, match="TimeoutError"):
            model.invoke(messages=[Message(role="user", content="Hello")], assistant_message=assistant_message)


class TestFormatFileForMessage:
    def _make_model(self):
        model = Gemini(api_key="test-key")
        return model

    @patch("agno.models.google.gemini.Part")
    def test_bytes_with_mime_type(self, mock_part):
        model = self._make_model()
        f = File(content=b"hello", mime_type="text/plain")
        model._format_file_for_message(f)
        mock_part.from_bytes.assert_called_once_with(mime_type="text/plain", data=b"hello")

    @patch("agno.models.google.gemini.Part")
    def test_bytes_without_mime_type_guesses_from_filename(self, mock_part):
        model = self._make_model()
        f = File(content=b"data", filename="report.pdf")
        f.mime_type = None
        model._format_file_for_message(f)
        mock_part.from_bytes.assert_called_once_with(mime_type="application/pdf", data=b"data")

    @patch("agno.models.google.gemini.Part")
    def test_bytes_without_mime_type_or_filename_falls_back(self, mock_part):
        model = self._make_model()
        f = File(content=b"data")
        f.mime_type = None
        model._format_file_for_message(f)
        mock_part.from_bytes.assert_called_once_with(mime_type="application/pdf", data=b"data")

    @patch("agno.models.google.gemini.Part")
    def test_gcs_uri_without_mime_type(self, mock_part):
        model = self._make_model()
        f = File(url="gs://bucket/file.csv")
        f.mime_type = None
        model._format_file_for_message(f)
        mock_part.from_uri.assert_called_once_with(file_uri="gs://bucket/file.csv", mime_type="text/csv")

    @patch("agno.models.google.gemini.Part")
    def test_https_url_with_mime_type_sends_as_uri(self, mock_part):
        model = self._make_model()
        f = File(url="https://example.com/report.pdf", mime_type="application/pdf")
        model._format_file_for_message(f)
        mock_part.from_uri.assert_called_once_with(
            file_uri="https://example.com/report.pdf", mime_type="application/pdf"
        )

    @patch("agno.models.google.gemini.Part")
    def test_https_url_without_mime_type_falls_through_to_download(self, mock_part):
        model = self._make_model()
        f = File(url="https://example.com/report.pdf")
        f.mime_type = None
        # Mock the download property to return content with detected MIME
        with patch.object(
            type(f), "file_url_content", new_callable=lambda: property(lambda self: (b"pdf-data", "application/pdf"))
        ):
            model._format_file_for_message(f)
        mock_part.from_uri.assert_not_called()
        mock_part.from_bytes.assert_called_once_with(mime_type="application/pdf", data=b"pdf-data")

    @patch("agno.models.google.gemini.Part")
    def test_local_file_without_mime_type(self, mock_part):
        model = self._make_model()
        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as tmp:
            tmp.write(b"hello world")
            tmp.flush()
            f = File(filepath=tmp.name)
            f.mime_type = None
            model._format_file_for_message(f)
            mock_part.from_bytes.assert_called_once_with(mime_type="text/plain", data=b"hello world")
            Path(tmp.name).unlink()

    @patch("agno.models.google.gemini.Part")
    def test_local_file_without_mime_type_or_extension_falls_back(self, mock_part):
        model = self._make_model()
        with tempfile.NamedTemporaryFile(suffix="", delete=False) as tmp:
            tmp.write(b"binary data")
            tmp.flush()
            f = File(filepath=tmp.name)
            f.mime_type = None
            model._format_file_for_message(f)
            mock_part.from_bytes.assert_called_once_with(mime_type="application/pdf", data=b"binary data")
            Path(tmp.name).unlink()


class TestFormatMessagesEmptyParts:
    """Test that messages with empty parts are filtered out before sending to Gemini API."""

    def _make_model(self):
        model = Gemini(api_key="test-key")
        return model

    def test_filters_message_with_none_content(self):
        """Messages with None content and no tool calls should be filtered out."""
        model = self._make_model()
        messages = [
            Message(role="system", content="You are helpful"),
            Message(role="user", content="Hello"),
            Message(role="assistant", content=None),  # empty parts
            Message(role="user", content="How are you?"),
        ]
        formatted, system_msg = model._format_messages(messages)
        # System message is extracted separately, not in formatted list.
        # The assistant message with None content is filtered out, and the two
        # consecutive user messages are merged into one (Gemini requires alternating roles).
        assert len(formatted) == 1
        assert len(formatted[0].parts) == 2
        assert all(msg.parts for msg in formatted)

    def test_filters_message_with_empty_list_content(self):
        """Messages with list content but no tool calls produce empty parts and should be filtered."""
        model = self._make_model()
        messages = [
            Message(role="user", content="Hello"),
            Message(role="assistant", content=["some list"]),  # list content, no tool calls -> empty parts
            Message(role="user", content="Next question"),
        ]
        formatted, system_msg = model._format_messages(messages)
        # The assistant message with list content (no tool_calls) falls through
        # the text content branch without adding parts, so it should be filtered.
        # The two consecutive user messages are merged (Gemini requires alternating roles).
        assert len(formatted) == 1
        assert len(formatted[0].parts) == 2
        for msg in formatted:
            assert msg.parts is not None
            assert len(msg.parts) > 0

    def test_keeps_message_with_valid_content(self):
        """Messages with valid string content should be kept."""
        model = self._make_model()
        messages = [
            Message(role="user", content="Hello"),
            Message(role="assistant", content="Hi there!"),
            Message(role="user", content="Thanks"),
        ]
        formatted, system_msg = model._format_messages(messages)
        assert len(formatted) == 3
        for msg in formatted:
            assert msg.parts is not None
            assert len(msg.parts) > 0

    def test_keeps_system_message_separate(self):
        """System messages should be extracted as system_message, not in formatted list."""
        model = self._make_model()
        messages = [
            Message(role="system", content="Be helpful"),
            Message(role="user", content="Hello"),
        ]
        formatted, system_msg = model._format_messages(messages)
        assert system_msg == "Be helpful"
        assert len(formatted) == 1

    def test_all_empty_parts_returns_empty_list(self):
        """If all non-system messages have empty parts, return empty formatted list."""
        model = self._make_model()
        messages = [
            Message(role="system", content="Be helpful"),
            Message(role="assistant", content=None),
        ]
        formatted, system_msg = model._format_messages(messages)
        assert system_msg == "Be helpful"
        assert len(formatted) == 0

    def test_mixed_valid_and_empty_messages(self):
        """Only empty-parts messages are filtered; valid ones are kept and consecutive same-role merged."""
        model = self._make_model()
        messages = [
            Message(role="user", content="First"),
            Message(role="assistant", content=None),  # will be filtered
            Message(role="user", content="Second"),
            Message(role="assistant", content="Response"),
            Message(role="assistant", content=None),  # will be filtered
            Message(role="user", content="Third"),
        ]
        formatted, system_msg = model._format_messages(messages)
        # After filtering empty assistants: user("First"), user("Second"), model("Response"), user("Third")
        # After merging consecutive same-role: user("First"+"Second"), model("Response"), user("Third")
        assert len(formatted) == 3
        roles = [msg.role for msg in formatted]
        assert roles == ["user", "model", "user"]

    def test_trailing_model_turn_gets_user_turn(self):
        """A request ending with a model turn gets a trailing user turn, because Gemini rejects it otherwise."""
        model = self._make_model()
        messages = [
            Message(role="user", content="What is 12 * 8?"),
            Message(role="assistant", content="<thinking>\n12 * 8 = 96\n</thinking>"),
        ]
        formatted, _ = model._format_messages(messages)
        assert [msg.role for msg in formatted] == ["user", "model", "user"]
        assert formatted[-1].parts[0].text == "continue"


def _tool_call(call_id: str, name: str, arguments: str = "{}") -> dict:
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


def test_format_messages_keeps_user_text_out_of_function_response_turn():
    """A user message after a tool result (e.g. stop_after_tool_call) must not be merged into it (#10455)."""
    model = Gemini(api_key="test-key")
    messages = [
        Message(role="user", content="call mark with X"),
        Message(role="assistant", tool_calls=[_tool_call("call-1", "mark", '{"emoji": "X"}')]),
        Message(role="tool", content="marked X", tool_call_id="call-1", tool_name="mark"),
        Message(role="user", content="say hello"),
    ]

    formatted, _ = model._format_messages(messages)

    assert [content.role for content in formatted] == ["user", "model", "user", "user"]
    function_response_turn = formatted[2]
    assert len(function_response_turn.parts) == 1
    assert function_response_turn.parts[0].function_response is not None
    assert function_response_turn.parts[0].function_response.name == "mark"
    assert len(formatted[3].parts) == 1
    assert formatted[3].parts[0].text == "say hello"


def test_format_messages_merges_parallel_function_responses():
    model = Gemini(api_key="test-key")
    messages = [
        Message(role="user", content="weather in Paris and Rome"),
        Message(
            role="assistant",
            tool_calls=[
                _tool_call("call-1", "get_weather", '{"city": "Paris"}'),
                _tool_call("call-2", "get_weather", '{"city": "Rome"}'),
            ],
        ),
        Message(role="tool", content="sunny", tool_call_id="call-1", tool_name="get_weather"),
        Message(role="tool", content="rainy", tool_call_id="call-2", tool_name="get_weather"),
        Message(role="user", content="thanks"),
    ]

    formatted, _ = model._format_messages(messages)

    assert [content.role for content in formatted] == ["user", "model", "user", "user"]
    responses = [part.function_response for part in formatted[2].parts]
    assert all(response is not None for response in responses)
    assert [response.response for response in responses] == [{"result": "sunny"}, {"result": "rainy"}]
    assert formatted[3].parts[0].text == "thanks"


def test_format_messages_nests_tool_result_media_in_function_response():
    model = Gemini(api_key="test-key")
    messages = [
        Message(
            role="tool",
            content="Document prepared",
            tool_call_id="call-123",
            tool_name="read_document_file",
            images=[Image(content=b"image-bytes", mime_type="image/png")],
            files=[File(content=b"pdf-bytes", mime_type="application/pdf")],
        )
    ]

    formatted, _ = model._format_messages(messages)

    assert len(formatted) == 1
    assert formatted[0].role == "user"
    assert len(formatted[0].parts) == 1

    function_response = formatted[0].parts[0].function_response
    assert function_response is not None
    assert function_response.name == "read_document_file"
    assert function_response.response == {"result": "Document prepared"}
    assert function_response.parts is not None
    assert [part.inline_data.mime_type for part in function_response.parts if part.inline_data] == [
        "image/png",
        "application/pdf",
    ]


def test_format_messages_keeps_unsupported_tool_result_media_as_sibling():
    model = Gemini(api_key="test-key")
    messages = [
        Message(
            role="tool",
            content="Video prepared",
            tool_call_id="call-123",
            tool_name="render_video",
            videos=[Video(content=b"video-bytes", mime_type="video/mp4")],
        )
    ]

    formatted, _ = model._format_messages(messages)

    assert len(formatted) == 1
    assert len(formatted[0].parts) == 2
    assert formatted[0].parts[0].function_response is not None
    assert formatted[0].parts[0].function_response.parts is None
    assert formatted[0].parts[1].inline_data is not None
    assert formatted[0].parts[1].inline_data.mime_type == "video/mp4"


def test_format_messages_keeps_tool_result_media_as_sibling_for_legacy_models():
    model = Gemini(id="gemini-2.5-flash", api_key="test-key")
    messages = [
        Message(
            role="tool",
            content="Document prepared",
            tool_call_id="call-123",
            tool_name="read_document_file",
            files=[File(content=b"pdf-bytes", mime_type="application/pdf")],
        )
    ]

    formatted, _ = model._format_messages(messages)

    assert len(formatted) == 1
    assert len(formatted[0].parts) == 2
    assert formatted[0].parts[0].function_response is not None
    assert formatted[0].parts[0].function_response.parts is None
    assert formatted[0].parts[1].inline_data is not None
    assert formatted[0].parts[1].inline_data.mime_type == "application/pdf"


def test_format_messages_nests_only_supported_vertex_tool_result_media():
    model = Gemini(id="gemini-3.5-flash", vertexai=True)
    messages = [
        Message(
            role="tool",
            content="Media prepared",
            tool_call_id="call-123",
            tool_name="render_media",
            videos=[Video(url="gs://bucket/video.mp4", mime_type="video/mp4")],
            files=[File(url="gs://bucket/document.pdf", mime_type="application/pdf")],
        )
    ]

    formatted, _ = model._format_messages(messages)

    assert len(formatted) == 1
    assert len(formatted[0].parts) == 2
    function_response = formatted[0].parts[0].function_response
    assert function_response is not None
    assert function_response.parts is not None
    assert [part.file_data.mime_type for part in function_response.parts if part.file_data] == ["application/pdf"]
    assert formatted[0].parts[1].file_data is not None
    assert formatted[0].parts[1].file_data.mime_type == "video/mp4"


class TestGeminiTimeout:
    """Test that the timeout parameter is correctly wired into the Gemini client."""

    def test_timeout_sets_http_options(self):
        """Test that timeout is converted to milliseconds and passed via http_options."""
        model = Gemini(api_key="test-key", timeout=30.0)

        with patch("agno.models.google.gemini.genai.Client") as mock_client_cls:
            model.get_client()

            _, kwargs = mock_client_cls.call_args
            assert "http_options" in kwargs
            assert kwargs["http_options"]["timeout"] == 30000

    def test_timeout_none_does_not_set_http_options(self):
        """Test that timeout is not added to http_options when timeout is None."""
        model = Gemini(api_key="test-key", timeout=None)

        with patch("agno.models.google.gemini.genai.Client") as mock_client_cls:
            model.get_client()

            _, kwargs = mock_client_cls.call_args
            assert "timeout" not in kwargs.get("http_options", {})

    def test_timeout_fractional_seconds(self):
        """Test that fractional seconds are correctly converted to integer milliseconds."""
        model = Gemini(api_key="test-key", timeout=1.5)

        with patch("agno.models.google.gemini.genai.Client") as mock_client_cls:
            model.get_client()

            _, kwargs = mock_client_cls.call_args
            assert kwargs["http_options"]["timeout"] == 1500

    def test_timeout_does_not_override_client_params_http_options(self):
        """Test that client_params http_options take precedence over timeout."""
        model = Gemini(
            api_key="test-key",
            timeout=30.0,
            client_params={"http_options": {"timeout": 60000}},
        )

        with patch("agno.models.google.gemini.genai.Client") as mock_client_cls:
            model.get_client()

            _, kwargs = mock_client_cls.call_args
            # client_params is applied after timeout, so it should override
            assert kwargs["http_options"]["timeout"] == 60000

    def test_timeout_with_vertexai(self):
        """Test that timeout works correctly in Vertex AI mode."""
        model = Gemini(
            vertexai=True,
            project_id="test-project",
            location="test-location",
            timeout=10.0,
        )

        with patch("agno.models.google.gemini.genai.Client") as mock_client_cls:
            model.get_client()

            _, kwargs = mock_client_cls.call_args
            assert kwargs["http_options"]["timeout"] == 10000
            assert kwargs["vertexai"] is True


class TestGeminiHeaders:
    def test_api_client_header_present(self):
        """Test that the API client header is automatically added."""
        from agno import __version__ as agno_version

        model = Gemini(api_key="test-key")

        with patch("agno.models.google.gemini.genai.Client") as mock_client_cls:
            model.get_client()

            _, kwargs = mock_client_cls.call_args
            assert "http_options" in kwargs
            assert "headers" in kwargs["http_options"]
            assert kwargs["http_options"]["headers"]["x-goog-api-client"] == f"agno/{agno_version}"

    def test_api_client_header_with_client_params(self):
        """Test that the API client header merges with existing headers in client_params."""
        from agno import __version__ as agno_version

        model = Gemini(
            api_key="test-key",
            client_params={"http_options": {"headers": {"custom-header": "value"}}},
        )

        with patch("agno.models.google.gemini.genai.Client") as mock_client_cls:
            model.get_client()

            _, kwargs = mock_client_cls.call_args
            assert "http_options" in kwargs
            assert "headers" in kwargs["http_options"]
            assert kwargs["http_options"]["headers"]["x-goog-api-client"] == f"agno/{agno_version}"
            assert kwargs["http_options"]["headers"]["custom-header"] == "value"


def test_parallel_search_requires_vertexai():
    """Test that parallel_search raises an error when vertexai is not enabled."""
    model = Gemini(
        vertexai=False,
        api_key="test-api-key",
        parallel_search=True,
        parallel_api_key="test-parallel-key",
    )

    with pytest.raises(ValueError, match="Parallel search grounding requires vertexai=True"):
        model.get_request_params()


def test_parallel_search_incompatible_with_google_search():
    """Test that parallel_search cannot be combined with google_search."""
    model = Gemini(
        vertexai=True,
        project_id="test-project",
        location="test-location",
        parallel_search=True,
        parallel_api_key="test-key",
        search=True,
    )

    with patch("agno.models.google.gemini.genai.Client"):
        with pytest.raises(ValueError, match="cannot be combined"):
            model.get_request_params()


def test_parallel_search_incompatible_with_grounding():
    """Test that parallel_search cannot be combined with grounding."""
    model = Gemini(
        vertexai=True,
        project_id="test-project",
        location="test-location",
        parallel_search=True,
        parallel_api_key="test-key",
        grounding=True,
    )

    with patch("agno.models.google.gemini.genai.Client"):
        with pytest.raises(ValueError, match="cannot be combined"):
            model.get_request_params()


def test_parallel_search_config_with_api_key():
    """Test that parallel_search is correctly configured with an explicit API key."""
    model = Gemini(
        vertexai=True,
        project_id="test-project",
        location="test-location",
        parallel_search=True,
        parallel_api_key="test-parallel-key",
    )

    with patch("agno.models.google.gemini.genai.Client"):
        request_params = model.get_request_params()

    assert "config" in request_params
    config = request_params["config"]
    assert config.tools is not None
    assert len(config.tools) == 1
    tool = config.tools[0]
    assert tool.parallel_ai_search is not None
    assert tool.parallel_ai_search.api_key == "test-parallel-key"


def test_parallel_search_config_without_api_key():
    """Test that parallel_search works without an API key (GCP Marketplace subscription)."""
    model = Gemini(
        vertexai=True,
        project_id="test-project",
        location="test-location",
        parallel_search=True,
    )

    with patch("agno.models.google.gemini.genai.Client"):
        with patch.dict("os.environ", {}, clear=False):
            import os

            env_backup = os.environ.pop("PARALLEL_API_KEY", None)
            try:
                request_params = model.get_request_params()
            finally:
                if env_backup is not None:
                    os.environ["PARALLEL_API_KEY"] = env_backup

    config = request_params["config"]
    assert config.tools is not None
    assert len(config.tools) == 1
    tool = config.tools[0]
    assert tool.parallel_ai_search is not None
    assert tool.parallel_ai_search.api_key is None


def test_parallel_search_with_env_var():
    """Test that parallel_search can use PARALLEL_API_KEY from environment."""
    model = Gemini(
        vertexai=True,
        project_id="test-project",
        location="test-location",
        parallel_search=True,
    )

    with patch("agno.models.google.gemini.genai.Client"):
        with patch.dict("os.environ", {"PARALLEL_API_KEY": "env-parallel-key"}):
            request_params = model.get_request_params()

    config = request_params["config"]
    assert config.tools is not None
    tool = config.tools[0]
    assert tool.parallel_ai_search is not None
    assert tool.parallel_ai_search.api_key == "env-parallel-key"


def test_parallel_search_with_custom_config():
    """Test that parallel_config is passed as custom_configs in the tool payload."""
    custom_config = {"source_policy": {"exclude_domains": ["example.com"]}}
    model = Gemini(
        vertexai=True,
        project_id="test-project",
        location="test-location",
        parallel_search=True,
        parallel_api_key="test-key",
        parallel_config=custom_config,
    )

    with patch("agno.models.google.gemini.genai.Client"):
        request_params = model.get_request_params()

    config = request_params["config"]
    tool = config.tools[0]
    assert tool.parallel_ai_search is not None
    assert tool.parallel_ai_search.api_key == "test-key"
    assert tool.parallel_ai_search.custom_configs == custom_config


def test_parallel_search_with_other_builtin_tools():
    """Test that parallel_search can coexist with url_context."""
    model = Gemini(
        vertexai=True,
        project_id="test-project",
        location="test-location",
        parallel_search=True,
        parallel_api_key="test-key",
        url_context=True,
    )

    with patch("agno.models.google.gemini.genai.Client"):
        request_params = model.get_request_params()

    config = request_params["config"]
    assert config.tools is not None
    assert len(config.tools) == 2
    tool_types = []
    for t in config.tools:
        if t.url_context is not None:
            tool_types.append("url_context")
        if t.parallel_ai_search is not None:
            tool_types.append("parallel_ai_search")
    assert "url_context" in tool_types
    assert "parallel_ai_search" in tool_types


def test_parallel_search_with_external_tools_logs_warning():
    """Test that parallel_search with external tools logs the builtin tools info."""
    model = Gemini(
        vertexai=True,
        project_id="test-project",
        location="test-location",
        parallel_search=True,
        parallel_api_key="test-key",
    )

    with patch("agno.models.google.gemini.genai.Client"):
        with patch("agno.models.google.gemini.log_info") as mock_info:
            model.get_request_params(tools=[{"type": "function", "function": {"name": "test_fn"}}])
            mock_info.assert_called_once_with("Built-in tools enabled. External tools will be disabled.")


# ---------------------------------------------------------------------------
# Multimodal File Search tests
# ---------------------------------------------------------------------------


class TestFileSearchStoreCreate:
    """Tests for create_file_search_store with the multimodal embedding_model param."""

    def test_create_with_embedding_model(self):
        """embedding_model should be forwarded in the config dict."""
        model = Gemini(api_key="test-key")
        mock_store = MagicMock(name="store")
        mock_store.name = "fileSearchStores/test"

        with patch.object(model, "get_client") as mock_get_client:
            mock_get_client.return_value.file_search_stores.create.return_value = mock_store

            result = model.create_file_search_store(
                display_name="Multimodal Catalog",
                embedding_model="models/gemini-embedding-2",
            )

        assert result is mock_store
        kwargs = mock_get_client.return_value.file_search_stores.create.call_args.kwargs
        assert kwargs["config"] == {
            "display_name": "Multimodal Catalog",
            "embedding_model": "models/gemini-embedding-2",
        }

    def test_create_without_embedding_model(self):
        """embedding_model should be omitted when not provided."""
        model = Gemini(api_key="test-key")
        mock_store = MagicMock(name="store")
        mock_store.name = "fileSearchStores/test"

        with patch.object(model, "get_client") as mock_get_client:
            mock_get_client.return_value.file_search_stores.create.return_value = mock_store

            model.create_file_search_store(display_name="Plain Store")

        kwargs = mock_get_client.return_value.file_search_stores.create.call_args.kwargs
        assert kwargs["config"] == {"display_name": "Plain Store"}
        assert "embedding_model" not in kwargs["config"]

    def test_create_with_no_args_passes_none_config(self):
        """No display_name or embedding_model should result in config=None."""
        model = Gemini(api_key="test-key")
        mock_store = MagicMock(name="store")
        mock_store.name = "fileSearchStores/test"

        with patch.object(model, "get_client") as mock_get_client:
            mock_get_client.return_value.file_search_stores.create.return_value = mock_store

            model.create_file_search_store()

        kwargs = mock_get_client.return_value.file_search_stores.create.call_args.kwargs
        assert kwargs["config"] is None


class TestFileSearchStoreUpload:
    """Tests for upload_to_file_search_store with the mime_type param."""

    def _make_image_file(self, suffix: str = ".jpeg") -> Path:
        tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
        tmp.write(b"fake image bytes")
        tmp.close()
        return Path(tmp.name)

    def test_upload_with_mime_type_jpeg(self):
        """mime_type should be forwarded in the config when provided."""
        model = Gemini(api_key="test-key")
        image_path = self._make_image_file(".jpeg")

        try:
            with patch.object(model, "get_client") as mock_get_client:
                mock_op = MagicMock(name="operation")
                mock_get_client.return_value.file_search_stores.upload_to_file_search_store.return_value = mock_op

                result = model.upload_to_file_search_store(
                    file_path=image_path,
                    store_name="fileSearchStores/test",
                    display_name="My Photo",
                    mime_type="image/jpeg",
                )

            assert result is mock_op
            kwargs = mock_get_client.return_value.file_search_stores.upload_to_file_search_store.call_args.kwargs
            assert kwargs["config"]["mime_type"] == "image/jpeg"
            assert kwargs["config"]["display_name"] == "My Photo"
        finally:
            image_path.unlink()

    def test_upload_with_mime_type_png(self):
        """mime_type=image/png should be forwarded for PNG uploads."""
        model = Gemini(api_key="test-key")
        image_path = self._make_image_file(".png")

        try:
            with patch.object(model, "get_client") as mock_get_client:
                mock_get_client.return_value.file_search_stores.upload_to_file_search_store.return_value = MagicMock()

                model.upload_to_file_search_store(
                    file_path=image_path,
                    store_name="fileSearchStores/test",
                    mime_type="image/png",
                )

            kwargs = mock_get_client.return_value.file_search_stores.upload_to_file_search_store.call_args.kwargs
            assert kwargs["config"]["mime_type"] == "image/png"
        finally:
            image_path.unlink()

    def test_upload_without_mime_type_omits_field(self):
        """mime_type should be absent from config when not provided."""
        model = Gemini(api_key="test-key")
        image_path = self._make_image_file(".pdf")

        try:
            with patch.object(model, "get_client") as mock_get_client:
                mock_get_client.return_value.file_search_stores.upload_to_file_search_store.return_value = MagicMock()

                model.upload_to_file_search_store(
                    file_path=image_path,
                    store_name="fileSearchStores/test",
                )

            kwargs = mock_get_client.return_value.file_search_stores.upload_to_file_search_store.call_args.kwargs
            config = kwargs["config"]
            # config may be None or a dict without mime_type
            if config is not None:
                assert "mime_type" not in config
        finally:
            image_path.unlink()

    def test_upload_missing_file_raises(self):
        """Upload should raise FileNotFoundError if the file doesn't exist."""
        model = Gemini(api_key="test-key")

        with pytest.raises(FileNotFoundError):
            model.upload_to_file_search_store(
                file_path=Path("/nonexistent/path/to/file.png"),
                store_name="fileSearchStores/test",
            )


class TestDownloadBlob:
    """Tests for download_blob (multimodal media citation download)."""

    def test_download_blob_calls_sdk_with_media_id(self):
        """download_blob should call download_media with media_id kwarg."""
        model = Gemini(api_key="test-key")
        media_id = "fileSearchStores/store-123/media/genai-api/blobref/blob-456"
        expected_bytes = b"image-content"

        with patch.object(model, "get_client") as mock_get_client:
            mock_get_client.return_value.file_search_stores.download_media.return_value = expected_bytes

            result = model.download_blob(media_id)

        assert result == expected_bytes
        mock_get_client.return_value.file_search_stores.download_media.assert_called_once_with(media_id=media_id)

    @pytest.mark.asyncio
    async def test_async_download_blob_calls_async_client(self):
        """async_download_blob should call the async client's download_media."""
        from unittest.mock import AsyncMock

        model = Gemini(api_key="test-key")
        media_id = "fileSearchStores/store-123/media/genai-api/blobref/blob-456"
        expected_bytes = b"image-content"

        with patch.object(model, "get_client") as mock_get_client:
            mock_get_client.return_value.aio.file_search_stores.download_media = AsyncMock(return_value=expected_bytes)

            result = await model.async_download_blob(media_id)

        assert result == expected_bytes
        mock_get_client.return_value.aio.file_search_stores.download_media.assert_awaited_once_with(media_id=media_id)


class TestFileSearchToolWiring:
    """Tests for file_search_store_names being wired into request params."""

    def test_file_search_store_names_added_as_builtin_tool(self):
        """When file_search_store_names is set, FileSearch tool should be in config.tools."""
        model = Gemini(
            api_key="test-key",
            file_search_store_names=["fileSearchStores/store-1"],
        )

        with patch("agno.models.google.gemini.genai.Client"):
            request_params = model.get_request_params()

        config = request_params["config"]
        assert config.tools is not None
        # Find the file_search tool
        file_search_tools = [t for t in config.tools if getattr(t, "file_search", None) is not None]
        assert len(file_search_tools) == 1
        assert file_search_tools[0].file_search.file_search_store_names == ["fileSearchStores/store-1"]

    def test_file_search_metadata_filter_forwarded(self):
        """metadata_filter should be forwarded into the FileSearch tool."""
        model = Gemini(
            api_key="test-key",
            file_search_store_names=["fileSearchStores/store-1"],
            file_search_metadata_filter='type="image"',
        )

        with patch("agno.models.google.gemini.genai.Client"):
            request_params = model.get_request_params()

        config = request_params["config"]
        file_search_tools = [t for t in config.tools if getattr(t, "file_search", None) is not None]
        assert file_search_tools[0].file_search.metadata_filter == 'type="image"'

    def test_no_file_search_tool_when_store_names_unset(self):
        """No FileSearch tool should be added when file_search_store_names is None."""
        model = Gemini(api_key="test-key")

        with patch("agno.models.google.gemini.genai.Client"):
            request_params = model.get_request_params()

        config = request_params.get("config")
        if config is None or config.tools is None:
            return  # No tools at all, which is the expected case
        file_search_tools = [t for t in config.tools if getattr(t, "file_search", None) is not None]
        assert len(file_search_tools) == 0


class TestGemini35ThinkingAndUsage:
    """Tests for Gemini 3/3.5 regional prefixes, thinking config routing, and streaming usage metrics."""

    def test_supports_multimodal_function_responses_with_regional_prefix(self):
        assert Gemini(id="au.gemini-3.5-flash")._supports_multimodal_function_responses() is True
        assert Gemini(id="eu.gemini-3.5-pro")._supports_multimodal_function_responses() is True
        assert Gemini(id="models/gemini-3.5-flash")._supports_multimodal_function_responses() is True
        assert Gemini(id="au.gemini-2.5-flash")._supports_multimodal_function_responses() is False

    def test_get_request_params_thinking_config_routing(self):
        # Gemini 3.5 Flash with thinking_budget=0 -> thinking_level=MINIMAL, include_thoughts=False
        m_flash = Gemini(id="au.gemini-3.5-flash", thinking_budget=0, api_key="test-key")
        cfg_flash = m_flash.get_request_params()["config"].thinking_config
        assert (
            str(
                cfg_flash.thinking_level.value
                if hasattr(cfg_flash.thinking_level, "value")
                else cfg_flash.thinking_level
            ).lower()
            == "minimal"
        )
        assert cfg_flash.include_thoughts is False
        assert cfg_flash.thinking_budget is None

        # Gemini 3.5 Pro with thinking_budget=0 -> clamped to thinking_level=LOW, include_thoughts=False
        m_pro = Gemini(id="gemini-3.5-pro", thinking_budget=0, api_key="test-key")
        cfg_pro = m_pro.get_request_params()["config"].thinking_config
        assert (
            str(
                cfg_pro.thinking_level.value if hasattr(cfg_pro.thinking_level, "value") else cfg_pro.thinking_level
            ).lower()
            == "low"
        )
        assert cfg_pro.include_thoughts is False
        assert cfg_pro.thinking_budget is None

        # Gemini 3.5 Pro with thinking_level="minimal" -> clamped to LOW
        m_pro_min = Gemini(id="gemini-3.5-pro", thinking_level="minimal", api_key="test-key")
        cfg_pro_min = m_pro_min.get_request_params()["config"].thinking_config
        assert (
            str(
                cfg_pro_min.thinking_level.value
                if hasattr(cfg_pro_min.thinking_level, "value")
                else cfg_pro_min.thinking_level
            ).lower()
            == "low"
        )

        # Gemini 2.5 Flash with thinking_level="low" -> mapped to thinking_budget=1024
        m_25 = Gemini(id="gemini-2.5-flash", thinking_level="low", api_key="test-key")
        cfg_25 = m_25.get_request_params()["config"].thinking_config
        assert cfg_25.thinking_budget == 1024
        assert cfg_25.thinking_level is None

        # Gemini 2.5 Pro with thinking_budget=0 -> clamped to minimum budget 128
        m_25_pro = Gemini(id="gemini-2.5-pro", thinking_budget=0, api_key="test-key")
        cfg_25_pro = m_25_pro.get_request_params()["config"].thinking_config
        assert cfg_25_pro.thinking_budget == 128

    def test_parse_provider_response_delta_trailing_usage_only_chunk(self):
        from google.genai.types import GenerateContentResponse, GenerateContentResponseUsageMetadata

        model = Gemini(id="gemini-3.5-flash", api_key="test-key")
        chunk = GenerateContentResponse(
            candidates=[],
            usage_metadata=GenerateContentResponseUsageMetadata(
                prompt_token_count=12,
                candidates_token_count=8,
                thoughts_token_count=20,
                total_token_count=40,
                cached_content_token_count=4,
            ),
        )
        delta = model._parse_provider_response_delta(chunk)
        assert delta.response_usage is not None
        assert delta.response_usage.input_tokens == 12
        assert delta.response_usage.output_tokens == 28
        assert delta.response_usage.reasoning_tokens == 20
        assert delta.response_usage.total_tokens == 40
        assert delta.response_usage.cache_read_tokens == 4

    def test_get_metrics_includes_thoughts_token_count_in_output_and_fallback_total(self):
        from google.genai.types import GenerateContentResponseUsageMetadata

        model = Gemini(id="gemini-3.5-flash", api_key="test-key")
        usage = GenerateContentResponseUsageMetadata(
            prompt_token_count=10,
            candidates_token_count=15,
            thoughts_token_count=25,
            total_token_count=None,
        )
        metrics = model._get_metrics(usage)
        assert metrics.input_tokens == 10
        assert metrics.output_tokens == 40
        assert metrics.reasoning_tokens == 25
        assert metrics.total_tokens == 50


def test_generation_config_dict_reaches_request_and_is_not_modified():
    generation_config = {"temperature": 0.1, "top_k": 5, "max_output_tokens": 256, "seed": 7}
    model = Gemini(api_key="test-key", generation_config=generation_config)

    config = model.get_request_params()["config"]

    assert config.temperature == 0.1
    assert config.top_k == 5
    assert config.max_output_tokens == 256
    assert config.seed == 7
    assert generation_config == {"temperature": 0.1, "top_k": 5, "max_output_tokens": 256, "seed": 7}


def test_generation_config_object_reaches_request():
    from google.genai.types import GenerateContentConfig

    model = Gemini(api_key="test-key", generation_config=GenerateContentConfig(temperature=0.3, top_p=0.8))

    config = model.get_request_params()["config"]

    assert config.temperature == 0.3
    assert config.top_p == 0.8


def test_generative_model_kwargs_reach_request():
    model = Gemini(api_key="test-key", generative_model_kwargs={"temperature": 0.2, "stop_sequences": ["END"]})

    config = model.get_request_params()["config"]

    assert config.temperature == 0.2
    assert config.stop_sequences == ["END"]


def test_explicit_field_still_overrides_generation_config():
    model = Gemini(api_key="test-key", temperature=0.9, generation_config={"temperature": 0.1, "top_k": 5})

    config = model.get_request_params()["config"]

    assert config.temperature == 0.9
    assert config.top_k == 5


def test_gemini_api_error_message_skips_an_aiohttp_text_method():
    """The async client's error carries an aiohttp response, whose ``text`` is a coroutine method."""

    class Response:
        async def text(self):
            return "unused"

    error = RuntimeError("503 UNAVAILABLE. The model is overloaded.")
    error.response = Response()  # type: ignore[attr-defined]

    assert Gemini._format_api_error(error) == "503 UNAVAILABLE. The model is overloaded."


def test_gemini_api_error_message_uses_a_response_body():
    error = RuntimeError("400 INVALID_ARGUMENT")
    error.response = MagicMock(text='{"error": {"message": "Unknown field"}}')  # type: ignore[attr-defined]

    assert Gemini._format_api_error(error) == '{"error": {"message": "Unknown field"}}'
