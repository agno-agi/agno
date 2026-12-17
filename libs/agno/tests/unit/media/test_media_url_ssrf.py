"""Tests for URL/IP, redirect, and size validation in media URL fetching."""

import gzip
import ipaddress
import socket
import threading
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

    def iter_bytes(self, chunk_size=None):
        return iter(self._chunks)

    async def aiter_bytes(self, chunk_size=None):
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


@pytest.fixture
def media_http_transport(monkeypatch):
    """Exercise HTTPX request construction and decoders without external I/O."""
    real_client, real_async_client = httpx.Client, httpx.AsyncClient
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: _public_addrinfo())

    def install(handler):
        transport = httpx.MockTransport(handler)
        monkeypatch.setattr(httpx, "Client", lambda **kwargs: real_client(transport=transport, **kwargs))
        monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_async_client(transport=transport, **kwargs))

    return install


async def _fetch_media(url, asynchronous, **kwargs):
    if asynchronous:
        return await abytes_and_mime_from_url(url, **kwargs)
    return bytes_and_mime_from_url(url, **kwargs)


@pytest.mark.asyncio
@pytest.mark.parametrize("asynchronous", [False, True])
async def test_compressed_media_returns_decoded_bytes(media_http_transport, asynchronous):
    content = b"<svg>media</svg>"
    media_http_transport(
        lambda request: httpx.Response(
            200,
            headers={"content-encoding": "gzip", "content-type": "image/svg+xml"},
            stream=httpx.ByteStream(gzip.compress(content)),
        )
    )
    result, mime = await _fetch_media("https://example.com/image.svg", asynchronous)
    assert result == content
    assert mime == "image/svg+xml"


@pytest.mark.asyncio
@pytest.mark.parametrize("asynchronous", [False, True])
async def test_download_limit_counts_decompressed_bytes(media_http_transport, asynchronous):
    compressed = gzip.compress(b"a" * 100_000)
    assert len(compressed) < 1000
    media_http_transport(
        lambda request: httpx.Response(
            200,
            headers={"content-encoding": "gzip", "content-length": str(len(compressed))},
            stream=httpx.ByteStream(compressed),
        )
    )
    with pytest.raises(ValueError, match="limit"):
        await _fetch_media("https://example.com/compressed", asynchronous, max_bytes=1000)


@pytest.mark.asyncio
async def test_async_dns_does_not_run_on_event_loop(media_http_transport, monkeypatch):
    media_http_transport(lambda request: httpx.Response(200, stream=httpx.ByteStream(b"media")))
    loop_thread = threading.get_ident()
    resolver_threads = []

    def resolve(*args, **kwargs):
        resolver_threads.append(threading.get_ident())
        return _public_addrinfo()

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    assert await abytes_and_mime_from_url("https://example.com/media") == (b"media", None)
    assert resolver_threads
    assert all(thread != loop_thread for thread in resolver_threads)


@pytest.mark.asyncio
@pytest.mark.parametrize("asynchronous", [False, True])
async def test_connect_failure_tries_the_next_validated_address(media_http_transport, monkeypatch, asynchronous):
    requests = []
    ipv6 = "2606:4700:4700::1111"

    def respond(request):
        requests.append(request)
        if request.url.host == ipv6:
            raise httpx.ConnectError("IPv6 is unreachable", request=request)
        return httpx.Response(200, stream=httpx.ByteStream(b"media"))

    media_http_transport(respond)
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", (ipv6, 443, 0, 0))] + _public_addrinfo(),
    )
    assert await _fetch_media("https://example.com/media", asynchronous) == (b"media", None)
    assert [request.url.host for request in requests] == [ipv6, "93.184.216.34"]
    assert all(request.headers["host"] == "example.com" for request in requests)
    assert all(request.extensions["sni_hostname"] == "example.com" for request in requests)


@pytest.mark.asyncio
@pytest.mark.parametrize("asynchronous", [False, True])
async def test_all_dns_addresses_are_validated_before_connecting(media_http_transport, monkeypatch, asynchronous):
    requests = []
    media_http_transport(lambda request: requests.append(request) or httpx.Response(200))
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: _public_addrinfo() + _private_addrinfo())
    with pytest.raises(ValueError, match="non-public"):
        await _fetch_media("https://example.com/media", asynchronous)
    assert requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("redirects", [5, 6])
async def test_media_redirect_limit_allows_five_hops(media_http_transport, asynchronous, redirects):
    requests = []

    def respond(request):
        requests.append(request)
        if len(requests) <= redirects:
            return httpx.Response(302, headers={"location": f"/hop-{len(requests)}"})
        return httpx.Response(200, stream=httpx.ByteStream(b"media"))

    media_http_transport(respond)
    if redirects == 5:
        assert await _fetch_media("https://example.com/media", asynchronous) == (b"media", None)
    else:
        with pytest.raises(ValueError, match="redirects"):
            await _fetch_media("https://example.com/media", asynchronous)
    assert len(requests) == 6


@pytest.mark.asyncio
@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("url", ["http://[::ffff:127.0.0.1]/", "http://mapped.example/media"])
async def test_mapped_ipv6_is_rejected_independently_of_python_patch_level(
    media_http_transport, monkeypatch, asynchronous, url
):
    media_http_transport(lambda request: httpx.Response(200, stream=httpx.ByteStream(b"media")))
    # Simulate Python patch levels where is_global did not inspect ipv4_mapped.
    monkeypatch.setattr(ipaddress.IPv6Address, "is_global", property(lambda self: True))
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: _private_addrinfo("::ffff:127.0.0.1"))
    with pytest.raises(ValueError, match="non-public"):
        await _fetch_media(url, asynchronous)


@pytest.mark.asyncio
@pytest.mark.parametrize("asynchronous", [False, True])
async def test_malformed_content_length_has_a_contextual_error(media_http_transport, asynchronous):
    media_http_transport(lambda request: httpx.Response(200, headers={"content-length": "invalid"}))
    with pytest.raises(ValueError, match="Content-Length"):
        await _fetch_media("https://example.com/media", asynchronous)
