import pytest

from agno.utils.tokens import (
    DEFAULT_IMAGE_HEIGHT,
    DEFAULT_IMAGE_WIDTH,
    _parse_image_dimensions_from_bytes,
)


@pytest.mark.parametrize(
    "img_type, data",
    [
        pytest.param("png", b"\x89PNG\r\n\x1a\n".ljust(23, b"\x00"), id="png"),
        pytest.param("gif", b"GIF89a".ljust(9, b"\x00"), id="gif"),
        pytest.param("jpeg", b"\xff\xd8", id="jpeg-no-marker"),
        pytest.param("jpeg", b"\xff\xd8\xff\xff", id="jpeg-ends-in-padding"),
        pytest.param("jpeg", b"\xff\xd8\xff\xe0\x00", id="jpeg-segment-length"),
        pytest.param("jpeg", b"\xff\xd8\xff\xc0\x00\x11\x08\x00\x2d\x00", id="jpeg-size-fields"),
        pytest.param("webp", b"RIFF\x00\x00\x00\x00WEBPVP8X".ljust(29, b"\x00"), id="webp-vp8x"),
        pytest.param("webp", b"RIFF\x00\x00\x00\x00WEBPVP8 ".ljust(29, b"\x00"), id="webp-vp8"),
        pytest.param("webp", b"RIFF\x00\x00\x00\x00WEBPVP8L".ljust(24, b"\x00"), id="webp-vp8l"),
    ],
)
def test_parse_image_dimensions_falls_back_on_truncated_headers(img_type, data):
    """Headers cut short of their size fields return the default dimensions."""
    assert _parse_image_dimensions_from_bytes(data, img_type) == (DEFAULT_IMAGE_WIDTH, DEFAULT_IMAGE_HEIGHT)
