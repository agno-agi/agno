"""Tests for URL/IP, redirect, and size validation in media URL fetching."""

import socket
from unittest.mock import MagicMock, patch

import httpx
import pytest

from agno.media.media import abytes_and_mime_from_url, bytes_and_mime_from_url


def _public_addrinfo(ip: str = "93.184.216.34", port: int = 443):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]


def _private_addrinfo(ip: str = "127.0.0.1", port: int = 80):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]


class _FakeStreamResponse:
    def __init__(self, status_code=200, headers=None, chunks=None):
        self.status_code = status_code
        self.headers = httpx.Headers(headers or {})
        self._chunks = chunks or []
        self.is_redirect = 300 <= status_code < 400 and "location" in self.headers

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}",
                request=httpx.Request("GET", "https://example.com"),
                response=httpx.Response(self.status_code),
            )

    def iter_raw(self):
        return iter(self._chunks)

    async def aiter_raw(self):
        for chunk in self._chunks:
            yield chunk

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "ftp://example.com/file.png",
        "https://user:pass@example.com/file.png",
        "http://localhost/secret.png",
        "http://sub.localhost/secret.png",
        "http://service.local/secret.png",
        "http://metadata.internal/secret.png",
        "http://127.0.0.1/secret.png",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/secret.png",
        "http://[::1]/secret.png",
    ],
)
def test_sync_rejects_unsafe_urls(bad_url):
    with pytest.raises(ValueError):
        bytes_and_mime_from_url(bad_url)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "https://user:pass@example.com/file.png",
        "http://localhost/secret.png",
        "http://169.254.169.254/latest/meta-data/",
    ],
)
async def test_async_rejects_unsafe_urls(bad_url):
    with pytest.raises(ValueError):
        await abytes_and_mime_from_url(bad_url)


def test_sync_rejects_dns_resolving_to_private_ip():
    with patch("agno.media.media.socket.getaddrinfo", return_value=_private_addrinfo("10.0.0.5")):
        with pytest.raises(ValueError):
            bytes_and_mime_from_url("https://rebind.example.com/image.png")


def test_sync_rejects_redirect_to_private_ip():
    redirect_resp = _FakeStreamResponse(status_code=302, headers={"location": "http://127.0.0.1/internal.png"})
    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.stream.return_value = redirect_resp

    with (
        patch("agno.media.media.socket.getaddrinfo", return_value=_public_addrinfo()),
        patch("httpx.Client", return_value=mock_client),
    ):
        with pytest.raises(ValueError):
            bytes_and_mime_from_url("https://example.com/image.png")


def test_sync_rejects_oversized_response():
    oversized = _FakeStreamResponse(status_code=200, headers={"content-length": str(100 * 1024 * 1024)})
    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.stream.return_value = oversized

    with (
        patch("agno.media.media.socket.getaddrinfo", return_value=_public_addrinfo()),
        patch("httpx.Client", return_value=mock_client),
    ):
        with pytest.raises(ValueError, match="limit"):
            bytes_and_mime_from_url("https://example.com/large.bin")


def test_sync_fetches_public_url_with_pinned_ip_and_redirect():
    hop1 = _FakeStreamResponse(status_code=302, headers={"location": "https://cdn.example.com/img.png"})
    hop2 = _FakeStreamResponse(
        status_code=200,
        headers={"content-type": "image/png; charset=utf-8"},
        chunks=[b"\x89PNG", b"DATA"],
    )
    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.stream.side_effect = [hop1, hop2]

    with (
        patch("agno.media.media.socket.getaddrinfo", return_value=_public_addrinfo("93.184.216.34")),
        patch("httpx.Client", return_value=mock_client),
    ):
        data, mime = bytes_and_mime_from_url("https://example.com/img.png")

    assert data == b"\x89PNGDATA"
    assert mime == "image/png"
    assert mock_client.stream.call_count == 2
    first_call = mock_client.stream.call_args_list[0]
    assert first_call.args[1].startswith("https://93.184.216.34/")
    assert first_call.kwargs["headers"]["Host"] == "example.com"
    assert first_call.kwargs["extensions"]["sni_hostname"] == "example.com"


@pytest.mark.asyncio
async def test_async_fetches_public_url_with_pinned_ip():
    ok_resp = _FakeStreamResponse(
        status_code=200,
        headers={"content-type": "image/jpeg"},
        chunks=[b"JPEG", b"BYTES"],
    )
    mock_client = MagicMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = False
    mock_client.stream.return_value = ok_resp

    with (
        patch("agno.media.media.socket.getaddrinfo", return_value=_public_addrinfo("93.184.216.34")),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        data, mime = await abytes_and_mime_from_url("https://example.com/photo.jpg")

    assert data == b"JPEGBYTES"
    assert mime == "image/jpeg"
