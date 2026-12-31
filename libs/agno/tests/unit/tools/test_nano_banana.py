from io import BytesIO
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image as PILImage

from agno.media import Image
from agno.tools.function import Function
from agno.tools.nano_banana import NanoBananaTools


def _png_bytes(color: str = "red") -> bytes:
    buffer = BytesIO()
    PILImage.new("RGB", (4, 4), color=color).save(buffer, format="PNG")
    return buffer.getvalue()


def _image_response(data: bytes) -> MagicMock:
    part = MagicMock()
    part.text = None
    part.inline_data.data = data
    part.inline_data.mime_type = "image/png"
    candidate = MagicMock()
    candidate.content.parts = [part]
    response = MagicMock()
    response.candidates = [candidate]
    response.usage_metadata = None
    return response


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.models.generate_content.return_value = _image_response(_png_bytes("yellow"))
    with patch("agno.tools.nano_banana.genai.Client", return_value=client):
        yield client


def test_default_model_is_nano_banana_3():
    tools = NanoBananaTools(api_key="fake_key")
    assert tools.model == "gemini-nano-banana-3"


def test_invalid_model_raises():
    with pytest.raises(ValueError, match="Invalid model"):
        NanoBananaTools(model="not-a-model", api_key="fake_key")


def test_create_image_text_only(mock_client):
    tools = NanoBananaTools(api_key="fake_key")

    result = tools.create_image("a banana")

    contents = mock_client.models.generate_content.call_args.kwargs["contents"]
    assert contents == ["a banana"]
    assert result.images is not None and len(result.images) == 1


def test_create_image_forwards_reference_images(mock_client):
    tools = NanoBananaTools(api_key="fake_key")
    reference = _png_bytes("red")

    result = tools.create_image(
        "recreate this in bananas",
        images=[Image(content=reference, mime_type="image/png")],
    )

    contents = mock_client.models.generate_content.call_args.kwargs["contents"]
    assert contents[0] == "recreate this in bananas"
    assert len(contents) == 2
    assert contents[1].inline_data.data == reference
    assert contents[1].inline_data.mime_type == "image/png"
    assert result.images is not None and len(result.images) == 1


def test_images_parameter_hidden_from_model_schema():
    tools = NanoBananaTools(api_key="fake_key")

    function = Function.from_callable(tools.create_image)

    assert "prompt" in function.parameters["properties"]
    assert "images" not in function.parameters["properties"]
