from agno.utils.tokens import (
    DEFAULT_IMAGE_HEIGHT,
    DEFAULT_IMAGE_WIDTH,
    _parse_image_dimensions_from_bytes,
)


def test_parse_image_dimensions_falls_back_on_truncated_headers():
    expected = (DEFAULT_IMAGE_WIDTH, DEFAULT_IMAGE_HEIGHT)
    assert _parse_image_dimensions_from_bytes(b"\x89PNG\r\n\x1a\nshort", "png") == expected
    assert _parse_image_dimensions_from_bytes(b"GIF89a", "gif") == expected
    assert _parse_image_dimensions_from_bytes(b"RIFF\x00\x00\x00\x00WEBP", "webp") == expected
    assert _parse_image_dimensions_from_bytes(b"\xff\xd8\xff\xe0", "jpeg") == expected
