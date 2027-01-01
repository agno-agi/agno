"""Public, same-origin single-page transport with bounded work.

DNS answers are pinned to the connection while the Host header and TLS server
name retain the original hostname, as in the documentation page fetcher.
"""

import asyncio
import ipaddress
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from typing import Optional, Tuple
from urllib.parse import urljoin, urlsplit

import httpx

_DNS_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="public-page-dns")


class PublicFetchError(ValueError):
    """A transport diagnostic safe to show to the caller."""


class PublicRedirectError(PublicFetchError):
    """Only expose a redirect target to the caller after same-origin validation."""

    def __init__(self, message: str, *, target: Optional[str] = None, permanent: bool = False):
        super().__init__(message)
        self.target = target
        self.permanent = permanent


async def _resolve(host: str, port: int):
    # Cancellation must not wait for the event loop's default DNS executor to shut down.
    return await asyncio.get_running_loop().run_in_executor(
        _DNS_POOL, lambda: socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    )


def public_url(url: str):
    parts = urlsplit(url)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.port not in (None, 80 if parts.scheme == "http" else 443)
    ):
        raise ValueError("Website Sources require a public HTTP(S) URL on a standard port")
    host = parts.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise PublicFetchError("Website Sources cannot read private network addresses")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return parts
    if not address.is_global:
        raise PublicFetchError("Website Sources cannot read private network addresses")
    return parts


async def _fetch(url: str, max_bytes: int, *, managed: bool = False, markdown: bool = False) -> Tuple[str, bytes, str]:
    origin = public_url(url)
    current = url
    permanent = True
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=10) as client:
        for _ in range(4):
            parts = public_url(current)
            if (parts.scheme, parts.hostname, parts.port) != (origin.scheme, origin.hostname, origin.port):
                # Never expose redirect credentials, paths, query strings or fragments.
                host = parts.hostname or ""
                destination = (
                    f"{parts.scheme}://{host}" if re.fullmatch(r"[a-z0-9.-]{1,253}", host) else "another origin"
                )
                raise PublicRedirectError(f"This site redirects to {destination}. Use the final public URL directly.")
            if managed:
                from agno.knowledge.reader.utils.urls import canonical_page_url

                if parts.query or "@" in parts.netloc or "\\" in current or len(current) > 2048:
                    raise PublicFetchError("Invalid website redirect")
                # The site root can select a locale. Individual pages must keep their identity.
                if origin.path not in ("", "/") and canonical_page_url(current) != canonical_page_url(url):
                    raise PublicRedirectError(
                        "Website redirected to a different page", target=current, permanent=permanent
                    )
            addresses = await _resolve(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
            ips = [str(item[4][0]) for item in addresses]
            if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):
                raise PublicFetchError("Website Sources cannot read private network addresses")
            # Never resolve the hostname a second time when establishing the connection.
            address = ips[0]
            authority = "[" + address + "]" if ":" in address else address
            pinned = parts._replace(netloc=authority, fragment="").geturl()
            async with client.stream(
                "GET",
                pinned,
                headers={
                    "Host": parts.netloc,
                    "Accept-Encoding": "identity",
                    **({"Accept": "text/markdown, text/html;q=0.9"} if markdown else {}),
                    "User-Agent": "Agno/website-ingestion (+https://github.com/agno-agi/agno)",
                },
                extensions={"sni_hostname": parts.hostname},
            ) as response:
                if response.is_redirect:
                    permanent = permanent and response.status_code in (301, 308)
                    current = urljoin(current, response.headers["location"])
                    continue
                response.raise_for_status()
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise PublicFetchError("Website Source must provide uncompressed content")
                length = response.headers.get("content-length")
                if length is not None and int(length) > max_bytes:
                    raise PublicFetchError("Website Source exceeds the download limit")
                body = bytearray()
                async for chunk in response.aiter_raw():
                    if len(body) + len(chunk) > max_bytes:
                        raise PublicFetchError("Website Source exceeds the download limit")
                    body.extend(chunk)
                return current, bytes(body), response.headers.get("content-type", "").partition(";")[0].strip().lower()
    raise PublicFetchError("Website Source has too many redirects")


async def afetch_public_page(url: str, max_bytes: int = 4 * 1024 * 1024, deadline: float = 30) -> Tuple[str, bytes]:
    """Bound DNS, redirects and streaming together, including slow trickle responses."""
    final, body, _ = await asyncio.wait_for(_fetch(url, max_bytes), timeout=deadline)
    return final, body


def fetch_public_page(url: str, max_bytes: int = 4 * 1024 * 1024, deadline: float = 30) -> Tuple[str, bytes]:
    """Synchronous counterpart, also usable by synchronous SDK code inside an event loop."""

    def run():
        return asyncio.run(afetch_public_page(url, max_bytes, deadline))

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return run()
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(run).result()
